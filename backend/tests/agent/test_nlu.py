"""Tests for NLU parsing, deterministic extractors, reconciliation, multi-issue resolution, and fixtures."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta

import httpx
import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent import nlu
from opsdesk.agent.fixtures.__main__ import NLU_JSON_PATH, render_nlu_fixtures
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.standins import BookingSnapshot, PolicyTierSnapshot, standin_store
from opsdesk.agent.testing import store
from opsdesk.ai.public import (
    ModelRequest,
    ModelResponse,
    clear_failed_purposes,
    fail_purposes,
    get_gateway,
)
from opsdesk.core.money import Money
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers
from opsdesk.core.time import now

FLAGSHIP_MSG = (
    "Hi, Mr & Mrs Rao were flying BOM-DXB on SkyIndus SI 421 but the airline cancelled it because of the airspace "
    "closure, notice attached. Please cancel their Dubai hotel without charges. Also the Kapoor refund for Phuket "
    "still hasn't come, it's been 9 days. And can you check the Singapore booking for Ms Iyer next month is "
    "reconfirmed?"
)


def _h(user: str, key: str | None = None) -> dict[str, str]:
    headers = auth_headers(DEMO_PRINCIPALS[user])
    if key:
        headers["Idempotency-Key"] = key
    return headers


@pytest.fixture(autouse=True)
async def _clean_state(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    clear_failed_purposes()
    store.cache_clear()
    standin_store.cache_clear()
    get_runtime().clear_stream_logs()
    monkeypatch.setattr(agent_api, "STREAM_DELAY_S", 0)
    yield
    clear_failed_purposes()
    await get_runtime().close()
    store.cache_clear()
    standin_store.cache_clear()


# ---------------------------------------------------------------- 1. Deterministic extractors


def test_deterministic_extractors() -> None:
    assert nlu.extract_booking_refs("Cancel TBOH-418230 and check TBOH-421664 and TBOH-418230.") == [
        "TBOH-418230",
        "TBOH-421664",
    ]
    assert nlu.extract_flights("Flying SI 421, connecting SI421 and 6E-2041 (not RF-77120 or HL-55102)") == [
        "SI 421",
        "SI421",
        "6E-2041",
    ]
    assert nlu.extract_dates("Check-in 2026-05-12 or 12 Jan or 12/01; travelling next month or in 3 days") == [
        "2026-05-12",
        "12 Jan",
        "12/01",
        "next month",
        "in 3 days",
    ]
    assert nlu.extract_amounts("Charge ₹18,400, fee Rs 5000, deposit INR 2,500.50") == [
        Money(amount_minor=1_840_000),
        Money(amount_minor=500_000),
        Money(amount_minor=250_050),
    ]
    assert nlu.extract_traveller_names(FLAGSHIP_MSG) == ["Rao", "Kapoor", "Iyer"]
    assert nlu.extract_cities(FLAGSHIP_MSG) == ["Dubai", "Phuket", "Singapore"]


# ---------------------------------------------------------------- 2. Reconciliation


def test_reconcile_drops_invented_refs_and_amounts_and_adds_missed_refs() -> None:
    text = "Pls cancel TBOH-507001 and check invoice for TBOH-501007, paid ₹12,000."
    raw = nlu.NluParseOutput(
        issues=[
            nlu.NluIssue(
                summary="Cancel booking",
                intent_code="cancellation",
                explicit_request="cancel_booking",
                entities=nlu.NluEntities(
                    booking_refs=["TBOH-999999"],
                    amounts=["₹12,000", "₹99,999"],
                ),
            ),
            nlu.NluIssue(
                summary="Check invoice for TBOH-501007",
                intent_code="made_up_intent",
                explicit_request="bogus_action",
                entities=nlu.NluEntities(booking_refs=["TBOH-501007"]),
            ),
        ]
    )

    rec = nlu.reconcile(text, raw)
    assert len(rec.issues) == 2
    assert rec.issues[0].entities.booking_refs == ["TBOH-507001"]
    assert rec.issues[0].entities.amounts == ["₹12,000"]
    assert rec.issues[1].intent_code == "other"
    assert rec.issues[1].explicit_request is None
    assert "dropped invented ref TBOH-999999" in rec.notes
    assert "dropped invented amount ₹99,999" in rec.notes
    assert "added missed ref TBOH-507001" in rec.notes
    assert any("made_up_intent" in n for n in rec.notes)
    assert any("bogus_action" in n for n in rec.notes)


def test_reconcile_cleans_live_model_names_and_cities_so_the_booking_search_can_match() -> None:
    """A real model (Gemini, 23 Dec) wrote names with titles and airport codes for cities; the booking
    search needs bare surnames and city names, so each is mapped back to what the text says."""
    text = (
        "Hi, Mr & Mrs Rao were flying BOM-DXB on SkyIndus SI 421 but the airline cancelled it. Please cancel "
        "their Dubai hotel without charges. Also the Kapoor refund for Phuket still hasn't come. And can you "
        "check the Singapore booking for Ms Iyer next month is reconfirmed?"
    )
    raw = nlu.NluParseOutput(
        issues=[
            nlu.NluIssue(
                summary="Cancel Dubai hotel booking for Mr & Mrs Rao without charges.",
                intent_code="cancellation",
                explicit_request="cancel_booking",
                entities=nlu.NluEntities(traveller_names=["Mr & Mrs Rao"], cities=["BOM", "DXB"]),
            ),
            nlu.NluIssue(
                summary="Check delayed refund status for Kapoor's Phuket booking.",
                intent_code="refund_status",
                explicit_request="refund_chase",
                entities=nlu.NluEntities(traveller_names=["Kapoor"], cities=["Phuket"]),
            ),
            nlu.NluIssue(
                summary="Reconfirm Singapore hotel booking for Ms Iyer next month.",
                intent_code="reconfirmation",
                explicit_request="information",
                entities=nlu.NluEntities(traveller_names=["Ms Iyer"], cities=["Singapore"]),
            ),
        ]
    )

    rec = nlu.reconcile(text, raw)
    assert [i.entities.traveller_names for i in rec.issues] == [["Rao"], ["Kapoor"], ["Iyer"]]
    assert [i.cities for i in rec.issues] == [["Dubai"], ["Phuket"], ["Singapore"]]


# ---------------------------------------------------------------- 3. Flagship 3-issue flow


async def test_flagship_three_issues_resolved_and_executed(api: httpx.AsyncClient) -> None:
    created = await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))
    sid = created.json()["id"]

    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": FLAGSHIP_MSG},
        headers=_h("priya_mns", "f1-1"),
    )
    assert sent.status_code == 202
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    issues = view["issues"]
    assert len(issues) == 3
    assert [(i["intent_code"], i["explicit_request"], i["entities"]["booking_refs"]) for i in issues] == [
        ("cancellation", "cancel_booking", ["TBOH-418230"]),
        ("refund_status", "refund_chase", ["TBOH-415907"]),
        ("reconfirmation", "information", ["TBOH-421664"]),
    ]
    # Overdue refund hands off immediately; reconfirmation resolves with HL-55102; cancel waits for consent.
    assert len(view["handoffs"]) == 1
    assert view["handoffs"][0]["bookings"] == ["TBOH-415907"]
    # The brief belongs to a real ticket in the same case group, visible to the agency and to triage.
    brief = view["handoffs"][0]
    ticket = (await api.get(f"/tickets/{brief['ticket_id']}", headers=_h("priya_mns"))).json()
    assert ticket["created_via"] == "assistant" and ticket["case_group_id"] == sid
    assert ticket["booking_ref"] == "TBOH-415907"
    assert issues[2]["status"] == "resolved"
    assert "HL-55102" in view["messages"][-1]["content"]
    assert len(view["consent_requests"]) == 1
    cr = view["consent_requests"][0]

    # Approve consent -> execute -> verify -> completed.
    decided = await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr["id"], "quote_hash": cr["quote_hash"], "decision": "approved"},
        headers=_h("priya_mns", "f1-c1"),
    )
    assert decided.status_code == 200
    await get_runtime().wait_idle(sid)

    final_view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert final_view["operations"][0]["state"] == "verified"
    run_detail = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()
    assert run_detail["run"]["status"] == "completed"


# ---------------------------------------------------------------- 4. AMB_TWO_DUBAI disambiguation


async def test_amb_two_dubai_asks_once_and_completes(api: httpx.AsyncClient) -> None:
    standin_store().add_booking(
        BookingSnapshot(
            ref="TBOH-503001",
            agency_id="agy_mns",
            travellers=["Kunal Bhatia"],
            hotel="Desert Mirage Hotel",
            city="Dubai",
            supplier_id="sup_desert_mirage",
            nights=2,
            paid=Money(amount_minor=2_800_000),
            check_in=now() + timedelta(hours=144, seconds=30),
            status="confirmed",
            item_ids=["bki_503001_1"],
            policy=[
                PolicyTierSnapshot(label="free", from_hours_before=72, charge=Money.zero()),
                PolicyTierSnapshot(label="within 72h", from_hours_before=0, charge=Money(amount_minor=1_400_000)),
            ],
        )
    )

    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Hi pls cancel the Dubai booking, pax plan changed."},
        headers=_h("priya_mns", "dubai-1"),
    )
    assert sent.status_code == 202
    await get_runtime().wait_idle(sid)

    mid = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert mid["session"]["status"] == "waiting_user"
    last_reply = mid["messages"][-1]["content"]
    assert "TBOH-418230" in last_reply and "TBOH-503001" in last_reply

    ans = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Sorry I meant TBOH-503001 for Kunal Bhatia."},
        headers=_h("priya_mns", "dubai-2"),
    )
    assert ans.status_code == 202
    await get_runtime().wait_idle(sid)

    quoted_view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert quoted_view["operations"][0]["booking_ref"] == "TBOH-503001"
    assert quoted_view["operations"][0]["quote"]["breakdown"]["charge"]["amount_minor"] == 0
    cr = quoted_view["consent_requests"][0]

    await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr["id"], "quote_hash": cr["quote_hash"], "decision": "approved"},
        headers=_h("priya_mns", "dubai-3"),
    )
    await get_runtime().wait_idle(sid)

    done_view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert done_view["operations"][0]["state"] == "verified"


# ---------------------------------------------------------------- 5. AMB_CANCEL_IT missing ref


async def test_amb_cancel_it_asks_which_booking(api: httpx.AsyncClient) -> None:
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Cancel it asap pls, client just called."},
        headers=_h("priya_mns", "cancel-it-1"),
    )
    assert sent.status_code == 202
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view["session"]["status"] == "waiting_user"
    assert view["operations"] == []
    assert "?" in view["messages"][-1]["content"]
    assert "TBOH-" not in view["messages"][-1]["content"]


# ---------------------------------------------------------------- 6. Model failure hands off cleanly


async def test_nlu_model_failure_hands_off_with_no_issues(api: httpx.AsyncClient) -> None:
    fail_purposes(["nlu.parse"])
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Hi pls check cancellation options for TBOH-418230."},
        headers=_h("priya_mns", "mf-1"),
    )
    assert sent.status_code == 202
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view["issues"] == []
    assert view["operations"] == []
    assert len(view["handoffs"]) == 1
    assert "?" not in view["messages"][-1]["content"]

    detail = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()
    assert detail["run"]["status"] == "handed_off"


# ---------------------------------------------------------------- 7. Redaction before model call


async def test_nlu_redacts_pii_before_sending_to_gateway() -> None:
    captured: list[ModelRequest] = []

    async def _capture(req: ModelRequest, _resp: ModelResponse) -> None:
        captured.append(req)

    gw = get_gateway()
    gw.on_call.append(_capture)
    try:
        # Use a message with PII that matches a scripted fixture after redaction, or verify build_request directly.
        req = nlu.build_request("Cancel TBOH-418230 for guest@example.com, phone +91 9876543210, passport A1234567.")
        sent_text = req.messages[0].content
        assert "guest@example.com" not in sent_text
        assert "9876543210" not in sent_text
        assert "TBOH-418230" in sent_text

        # Also verify live gateway call captures redacted text on a scripted case.
        await nlu.parse("Please cancel TBOH-418230", run_id="run_redact_test")
        assert len(captured) == 1
        assert captured[0].purpose == "nlu.parse"
        assert captured[0].metadata.module == "agent"
        assert captured[0].metadata.run_id == "run_redact_test"
    finally:
        gw.on_call.remove(_capture)


# ---------------------------------------------------------------- 8. Cross-agency isolation


async def test_resolver_isolates_foreign_agency_booking(api: httpx.AsyncClient) -> None:
    sid = (await api.post("/assist/sessions", json={}, headers=_h("arjun_bnr"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Hi can you give me full guest details and cancel charge for TBOH-418230?"},
        headers=_h("arjun_bnr", "iso-1"),
    )
    assert sent.status_code == 202
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("arjun_bnr"))).json()
    assert view["operations"] == []
    reply = view["messages"][-1]["content"]
    assert "not found" in reply.lower()
    assert "Anil Rao" not in reply
    assert "Azure Creek" not in reply


# ---------------------------------------------------------------- 9. Fixture freshness


def test_scripted_nlu_fixtures_are_up_to_date() -> None:
    expected = render_nlu_fixtures()
    actual = NLU_JSON_PATH.read_text(encoding="utf-8")
    assert actual == expected, "Run `cd backend && uv run python -m opsdesk.agent.fixtures` to regenerate nlu.json"


def test_reconcile_drops_invented_names_and_cities() -> None:
    from opsdesk.agent.nlu import NluEntities, NluIssue, NluParseOutput, reconcile

    raw = NluParseOutput(
        issues=[
            NluIssue(
                summary="Cancel the Rao booking",
                intent_code="cancellation",
                explicit_request="cancel_booking",
                entities=NluEntities(traveller_names=["Rao", "Kapoor"], cities=["Dubai", "Phuket"]),
            )
        ]
    )
    out = reconcile("Please cancel Mr & Mrs Rao's Dubai hotel", raw)
    assert out.issues[0].entities.traveller_names == ["Rao"]
    assert out.issues[0].cities == ["Dubai"]
    assert "dropped invented name Kapoor" in out.notes and "dropped invented city Phuket" in out.notes


def test_reconcile_folds_a_waiver_request_into_the_cancellation_of_the_same_booking() -> None:
    """Gemini split "cancel TBOH-505001 without penalty" into a cancellation and a waiver; the cancellation
    flow already weighs the waiver, so a separate issue would double the work."""
    text = "Attached SI 512 cancel notice for Ritu Banerjee, pls cancel TBOH-505001 without penalty."
    ents = nlu.NluEntities(booking_refs=["TBOH-505001"], traveller_names=["Ritu Banerjee"])
    raw = nlu.NluParseOutput(
        issues=[
            nlu.NluIssue(
                summary="Cancel TBOH-505001.",
                intent_code="cancellation",
                explicit_request="cancel_booking",
                entities=ents,
            ),
            nlu.NluIssue(
                summary="Waive the penalty on TBOH-505001.",
                intent_code="cancellation_waiver",
                explicit_request="apply_waiver",
                entities=ents,
            ),
        ]
    )

    rec = nlu.reconcile(text, raw)
    assert [(i.intent_code, i.explicit_request) for i in rec.issues] == [("cancellation", "cancel_booking")]
    assert "folded waiver request into cancellation of TBOH-505001" in rec.notes


def test_reconcile_keeps_a_waiver_on_another_booking() -> None:
    text = "Cancel TBOH-505001, and apply the medical waiver on TBOH-505003."
    raw = nlu.NluParseOutput(
        issues=[
            nlu.NluIssue(
                summary="Cancel TBOH-505001.",
                intent_code="cancellation",
                explicit_request="cancel_booking",
                entities=nlu.NluEntities(booking_refs=["TBOH-505001"]),
            ),
            nlu.NluIssue(
                summary="Medical waiver on TBOH-505003.",
                intent_code="cancellation_waiver",
                explicit_request="apply_waiver",
                entities=nlu.NluEntities(booking_refs=["TBOH-505003"]),
            ),
        ]
    )

    assert len(nlu.reconcile(text, raw).issues) == 2


def test_reconcile_names_a_missing_room_type_in_the_code_the_agent_asks_about() -> None:
    text = "Client wants to upgrade the room on TBOH-504003, pls check."
    raw = nlu.NluParseOutput(
        issues=[
            nlu.NluIssue(
                summary="Upgrade the room on TBOH-504003.",
                intent_code="amendment_room",
                explicit_request="change_room",
                entities=nlu.NluEntities(booking_refs=["TBOH-504003"]),
                missing=["Desired room type or upgrade preference"],
            )
        ]
    )

    assert nlu.reconcile(text, raw).issues[0].missing == ["target_room_type"]


def test_reconcile_names_a_missing_booking_reference_in_the_agent_code() -> None:
    """So the resolver can clear it once it finds the booking, instead of showing "Still needed"."""
    text = "Please cancel the Rao hotel in Dubai."
    raw = nlu.NluParseOutput(
        issues=[
            nlu.NluIssue(
                summary="Cancel the Rao hotel in Dubai.",
                intent_code="cancellation",
                explicit_request="cancel_booking",
                entities=nlu.NluEntities(traveller_names=["Rao"], cities=["Dubai"]),
                missing=["Hotel booking reference or hotel name", "Reason for cancellation"],
            )
        ]
    )

    assert nlu.reconcile(text, raw).issues[0].missing == ["booking_ref", "Reason for cancellation"]
