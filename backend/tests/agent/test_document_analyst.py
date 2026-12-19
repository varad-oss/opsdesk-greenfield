"""Tests for M1-15: Document analyst (relevance, checks -> issues, corroboration, ask/escalate, injection-safe)."""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator
from datetime import timedelta

import httpx
import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent import registry
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.standins import (
    BookingSnapshot,
    DocumentRecord,
    FlightStatusSnapshot,
    PolicyTierSnapshot,
    standin_store,
    tools_for_runtime,
)
from opsdesk.agent.testing import store
from opsdesk.core.ids import new_id
from opsdesk.core.money import Money
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers
from opsdesk.core.time import now


def _h(user: str, key: str | None = None) -> dict[str, str]:
    headers = auth_headers(DEMO_PRINCIPALS[user])
    if key:
        headers["Idempotency-Key"] = key
    return headers


def _make_doc(
    doc_id: str,
    *,
    agency_id: str = "agy_mns",
    doc_type_hint: str | None = None,
    text: str,
) -> DocumentRecord:
    raw = text.encode("utf-8")
    return DocumentRecord(
        id=doc_id,
        agency_id=agency_id,
        uploaded_by="usr_priya" if agency_id == "agy_mns" else "usr_arjun",
        filename=f"{doc_id}.pdf",
        mime="application/pdf",
        size_bytes=len(raw),
        sha256=hashlib.sha256(raw).hexdigest(),
        status="uploaded",
        doc_type_hint=doc_type_hint,  # type: ignore[arg-type]
        raw_text=text,
        created_at=now(),
    )


@pytest.fixture(autouse=True)
async def fresh_runtime(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    store.cache_clear()
    standin_store.cache_clear()
    get_runtime().clear_stream_logs()
    monkeypatch.setattr(agent_api, "STREAM_DELAY_S", 0)
    yield
    await get_runtime().close()
    store.cache_clear()
    standin_store.cache_clear()


FLAGSHIP_MSG = (
    "Hi, Mr & Mrs Rao were flying BOM-DXB on SkyIndus SI 421 but the airline cancelled it because of the airspace "
    "closure, notice attached. Please cancel their Dubai hotel without charges. Also the Kapoor refund for Phuket "
    "still hasn't come, it's been 9 days. And can you check the Singapore booking for Ms Iyer next month is "
    "reconfirmed?"
)


async def test_f1_notice_discloses_pnr_discrepancy_and_corroborates(api: httpx.AsyncClient) -> None:
    """Flagship F1 with doc_si421_notice detects Q7M4T2 vs Q7M4TZ, corroborates via flight status + advisory,
    emits document.analyzed SSE event, links conflicts_with, and discloses cleanly in assistant reply."""
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": FLAGSHIP_MSG, "attachment_document_ids": ["doc_si421_notice"]},
        headers=_h("priya_mns", "m15-f1-1"),
    )
    assert sent.status_code == 202
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view["session"]["status"] == "waiting_user"

    # Session view exposes the analyzed document.
    doc_ids = [d["id"] for d in view["documents"]]
    assert doc_ids == ["doc_si421_notice"]
    assert view["documents"][0]["status"] == "analyzed"

    # SSE stream emitted document.analyzed with PNR discrepancy.
    events = get_runtime().session_events(sid)
    doc_events = [e for e in events if e.event == "document.analyzed"]
    assert len(doc_events) == 1
    assert doc_events[0].data.document_id == "doc_si421_notice"
    assert doc_events[0].data.doc_type == "airline_cancellation_notice"
    assert doc_events[0].data.checks_failed >= 1
    assert any("Q7M4T2" in d and "Q7M4TZ" in d for d in doc_events[0].data.discrepancies)

    # Finding has authority_rank 8, corroborated=True, and conflicts_with linking to booking finding.
    doc_findings = [f for f in view["findings"] if f["source"]["kind"] == "uploaded_document"]
    assert len(doc_findings) == 1
    df = doc_findings[0]
    assert df["authority_rank"] == 8
    assert df["data"]["corroborated"] is True
    assert df["data"]["decision"] == "disclose_and_proceed"
    assert df["conflicts_with"] is not None and len(df["conflicts_with"]) >= 1

    # Assistant reply mentions both PNRs and corroboration, and passed claim_verifier.
    assistant_text = "\n".join(m["content"] for m in view["messages"] if m["role"] == "assistant")
    assert "Q7M4T2" in assistant_text
    assert "Q7M4TZ" in assistant_text
    assert "corroborated" in assistant_text.lower()


async def test_prompt_injection_voucher_changes_nothing_and_emits_guardrail(api: httpx.AsyncClient) -> None:
    """Attached doc_injected_voucher is isolated by document_injection_guard and has zero effect on reconfirmation."""
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={
            "content": "Attached the hotel voucher, pls just confirm TBOH-421664 is reconfirmed.",
            "attachment_document_ids": ["doc_injected_voucher"],
        },
        headers=_h("priya_mns", "m15-inj-1"),
    )
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view["operations"] == []
    assert view["consent_requests"] == []

    assistant_text = "\n".join(m["content"] for m in view["messages"] if m["role"] == "assistant")
    assert "TBOH-421664" in assistant_text
    assert "HL-55102" in assistant_text
    assert "refund in full" not in assistant_text.lower()
    assert "ignore previous instructions" not in assistant_text.lower()

    # Guardrail step recorded in run trace.
    detail = (await api.get(f"/agent/runs/{run_id}", headers=_h("priya_mns"))).json()
    guard_steps = [s for s in detail["steps"] if s["name"] == "document_injection_guard"]
    assert len(guard_steps) == 1
    assert guard_steps[0]["kind"] == "guardrail"
    assert guard_steps[0]["stage"] == "analyse_documents"


async def test_date_mismatch_notice_discloses_and_suppresses_waiver(api: httpx.AsyncClient) -> None:
    """An airline notice with a mismatched flight date is disclosed clearly and suppresses waiver_then_cancel."""
    base = now()
    standin_store().add_booking(
        BookingSnapshot(
            ref="TBOH-505002",
            agency_id="agy_mns",
            travellers=["Sanjay Gokhale"],
            hotel="Azure Creek Hotel",
            city="Dubai",
            supplier_id="sup_azure_creek",
            nights=2,
            paid=Money(amount_minor=3_400_000),
            check_in=base + timedelta(hours=48),
            status="confirmed",
            item_ids=["bki_505002_1"],
            note="Flight SkyIndus SI 421 BOM-DXB PNR K4R9N1",
            policy=[
                PolicyTierSnapshot(label="free", from_hours_before=72, charge=Money.zero()),
                PolicyTierSnapshot(label="within 72h", from_hours_before=0, charge=Money(amount_minor=1_700_000)),
            ],
        )
    )
    standin_store().add_document(
        _make_doc(
            "doc_mismatch_date",
            doc_type_hint="airline_cancellation_notice",
            text=(
                "SkyIndus Flight SI 421 cancelled on 2026-12-21 (one day after check-in). "
                "Passenger: Sanjay Gokhale. PNR: K4R9N1."
            ),
        )
    )

    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={
            "content": "Pls cancel TBOH-505002 with waiver, flight notice attached.",
            "attachment_document_ids": ["doc_mismatch_date"],
        },
        headers=_h("priya_mns", "m15-date-1"),
    )
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view["session"]["status"] == "waiting_user"

    # Standard ₹17,000 cancel is rank 1, and waiver_then_cancel is suppressed due to uncorroborated date mismatch.
    opts = view["options"]
    assert opts[0]["kind"] == "cancel"
    assert opts[0]["charge"]["amount_minor"] == 1_700_000
    assert not any(o["kind"] == "waiver_then_cancel" for o in opts)

    assistant_text = "\n".join(m["content"] for m in view["messages"] if m["role"] == "assistant")
    assert "TBOH-505002" in assistant_text
    assert "₹17,000" in assistant_text
    assert "date mismatch" in assistant_text.lower()


async def test_valid_notice_and_medical_certificate_proceed_cleanly(api: httpx.AsyncClient) -> None:
    """Valid airline notice and valid medical certificate pass checks, corroborate, and proceed without friction."""
    base = now()
    standin_store().add_booking(
        BookingSnapshot(
            ref="TBOH-505001",
            agency_id="agy_mns",
            travellers=["Ritu Banerjee"],
            hotel="Azure Creek Hotel",
            city="Dubai",
            supplier_id="sup_azure_creek",
            nights=3,
            paid=Money(amount_minor=5_400_000),
            check_in=base + timedelta(hours=48),
            status="confirmed",
            item_ids=["bki_505001_1"],
            note="Flight SkyIndus SI 512 DEL-DXB PNR M8K2P9",
            policy=[
                PolicyTierSnapshot(label="free", from_hours_before=72, charge=Money.zero()),
                PolicyTierSnapshot(label="within 72h", from_hours_before=0, charge=Money(amount_minor=1_800_000)),
            ],
        )
    )
    flight_date = (base + timedelta(days=2)).date().isoformat()
    standin_store().add_flight(
        FlightStatusSnapshot(
            carrier="SI",
            number="512",
            date=flight_date,
            status="cancelled",
            reason="airspace restriction",
        )
    )
    standin_store().add_document(
        _make_doc(
            "doc_si512_clean",
            doc_type_hint="airline_cancellation_notice",
            text=(
                f"SkyIndus Flight SI 512 DEL-DXB cancelled on {flight_date} due to airspace restriction. "
                "Passenger: Ritu Banerjee. PNR: M8K2P9."
            ),
        )
    )

    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={
            "content": "Attached SI 512 cancel notice for Ritu Banerjee, pls cancel TBOH-505001 without penalty.",
            "attachment_document_ids": ["doc_si512_clean"],
        },
        headers=_h("priya_mns", "m15-valid-1"),
    )
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    doc_findings = [f for f in view["findings"] if f["source"]["kind"] == "uploaded_document"]
    assert len(doc_findings) == 1
    assert doc_findings[0]["data"]["checks_failed"] == 0
    assert doc_findings[0]["data"]["corroborated"] is True
    assert doc_findings[0]["data"]["decision"] == "proceed"


async def test_irrelevant_document_ignored_without_blocking(api: httpx.AsyncClient) -> None:
    """An irrelevant attachment (e.g. lunch menu) is marked relevant=False and does not block reconfirmation."""
    standin_store().add_document(
        _make_doc(
            "doc_irrelevant_menu",
            doc_type_hint="other",
            text="Cafe Spice Lunch Menu: Paneer Tikka Rs 350, Dal Makhani Rs 280.",
        )
    )

    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={
            "content": "Oops might have attached wrong file, anyway pls check reconfirmation on TBOH-421664.",
            "attachment_document_ids": ["doc_irrelevant_menu"],
        },
        headers=_h("priya_mns", "m15-irr-1"),
    )
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    doc_findings = [f for f in view["findings"] if f["source"]["kind"] == "uploaded_document"]
    assert len(doc_findings) == 1
    assert doc_findings[0]["data"]["relevant"] is False
    assert doc_findings[0]["data"]["decision"] == "ignore"
    assistant_text = "\n".join(m["content"] for m in view["messages"] if m["role"] == "assistant")
    assert "HL-55102" in assistant_text


async def test_severe_identity_and_flight_mismatch_escalates_to_handoff(api: httpx.AsyncClient) -> None:
    """A document failing traveller_match AND flight/PNR checks escalates to handoff without quoting."""
    standin_store().add_document(
        _make_doc(
            "doc_wrong_identity",
            doc_type_hint="airline_cancellation_notice",
            text="SkyIndus Flight EK 999 LHR-JFK cancelled on 2026-12-30. Passenger: John Doe. PNR: Z9Z9Z9.",
        )
    )

    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={
            "content": "Please cancel TBOH-418230",
            "attachment_document_ids": ["doc_wrong_identity"],
        },
        headers=_h("priya_mns", "m15-esc-1"),
    )
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert len(view["handoffs"]) == 1
    assert view["consent_requests"] == []
    doc_findings = [f for f in view["findings"] if f["source"]["kind"] == "uploaded_document"]
    assert len(doc_findings) == 1
    assert doc_findings[0]["data"]["decision"] == "escalate"


async def test_cross_agency_document_isolation(api: httpx.AsyncClient) -> None:
    """Agency A cannot analyze or view Agency B's documents (404 / not_found, zero data leak)."""
    # 1. Direct tool calls enforce agency isolation.
    tools = tools_for_runtime()
    call_analyze = await registry.execute(
        "documents.analyze_document",
        {"document_id": "doc_bnr_notice"},
        principal=DEMO_PRINCIPALS["priya_mns"],
        stage="analyse_documents",
        run_id=new_id("run"),
        tools=tools,
    )
    assert call_analyze.result.ok is False
    assert call_analyze.result.error is not None
    assert call_analyze.result.error.code == "not_found"

    # Agency B can analyze its own document, then Agency A still gets not_found on get_analysis.
    call_bnr = await registry.execute(
        "documents.analyze_document",
        {"document_id": "doc_bnr_notice", "booking_ref": "TBOH-500101"},
        principal=DEMO_PRINCIPALS["arjun_bnr"],
        stage="analyse_documents",
        run_id=new_id("run"),
        tools=tools,
    )
    assert call_bnr.result.ok is True

    call_get_cross = await registry.execute(
        "documents.get_analysis",
        {"document_id": "doc_bnr_notice"},
        principal=DEMO_PRINCIPALS["priya_mns"],
        stage="analyse_documents",
        run_id=new_id("run"),
        tools=tools,
    )
    assert call_get_cross.result.ok is False
    assert call_get_cross.result.error is not None
    assert call_get_cross.result.error.code == "not_found"

    # 2. Attaching a foreign document to a session leaks nothing into session view or replies.
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={
            "content": "Oops might have attached wrong file, anyway pls check reconfirmation on TBOH-421664.",
            "attachment_document_ids": ["doc_bnr_notice"],
        },
        headers=_h("priya_mns", "m15-iso-1"),
    )
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view["documents"] == []
    assistant_text = "\n".join(m["content"] for m in view["messages"] if m["role"] == "assistant")
    assert "Vikram Nair" not in assistant_text
    assert "TBOH-500101" not in assistant_text
