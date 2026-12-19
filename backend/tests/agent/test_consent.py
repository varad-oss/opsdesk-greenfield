"""Tests for the consent manager, requote/supersede lifecycle, natural-language consent, and isolation."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent import consent
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.schemas import (
    ConsentCondition,
    LedgerOperation,
    LedgerQuote,
    LedgerQuoteBreakdown,
)
from opsdesk.agent.standins import BookingSnapshot, PolicyTierSnapshot, _quote_valid_until, standin_store
from opsdesk.agent.testing import store
from opsdesk.core.errors import ProblemError
from opsdesk.core.money import Money
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers
from opsdesk.core.time import frozen, now


def _h(user: str, key: str | None = None) -> dict[str, str]:
    headers = auth_headers(DEMO_PRINCIPALS[user])
    if key:
        headers["Idempotency-Key"] = key
    return headers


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


def _sample_operation(
    *,
    op_id: str = "opn_1",
    charge_minor: int = 1_840_000,
    refund_minor: int = 3_680_000,
    quote_hash: str = "a" * 64,
    conditions_text: str | None = "Supplier waiver valid only if cancelled before 18:00 local time.",
    waiver_applied: str | None = None,
    params: dict[str, object] | None = None,
    valid_until: datetime | None = None,
) -> LedgerOperation:
    base = now()
    quote = LedgerQuote(
        id="qte_1",
        operation_type="cancel_booking",
        booking_ref="TBOH-418230",
        item_ids=["bki_418230_1"],
        params=dict(params or {}),
        breakdown=LedgerQuoteBreakdown(
            charge=Money(amount_minor=charge_minor),
            refund=Money(amount_minor=refund_minor),
            fees=Money.zero(),
            waiver_applied=waiver_applied,
        ),
        policy_version="pol_v1",
        policy_tier_label="1 night",
        conditions_text=conditions_text,
        valid_until=valid_until or (base + timedelta(minutes=30)),
        quote_hash=quote_hash,
        created_at=base,
    )
    return LedgerOperation(
        id=op_id,
        session_id="ses_1",
        agency_id="agy_mns",
        type="cancel_booking",
        booking_ref="TBOH-418230",
        state="awaiting_consent",
        quote=quote,
        created_by={"kind": "user", "id": "usr_priya_mns", "display_name": "Priya"},
    )


# ---------------------------------------------------------------- unit tests


def test_create_request_includes_max_charge_waiver_and_verbatim_conditions() -> None:
    conditions = "Supplier waiver applies only to check-in within 48h and non-refundable extras remain excluded."
    op = _sample_operation(
        charge_minor=0,
        refund_minor=5_520_000,
        conditions_text=conditions,
        waiver_applied="wav_99",
        params={"waiver_id": "wav_99"},
    )
    cr = consent.create_request(
        op,
        session_id="ses_1",
        issue_id="iss_1",
        request_id="crq_1",
        booking_label="TBOH-418230 (Azure Creek Hotel, Dubai)",
    )
    assert cr.state == "pending"
    assert cr.charge == Money.zero()
    assert cr.quote_hash == op.quote.quote_hash
    assert conditions in cr.summary_text
    assert ConsentCondition(type="max_charge", value=Money.zero()) in cr.conditions_offered
    assert ConsentCondition(type="waiver_approved", value="wav_99") in cr.conditions_offered


def test_validate_decision_lifecycle_rules() -> None:
    t0 = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)
    op = _sample_operation(valid_until=t0 + timedelta(minutes=30))
    cr = consent.create_request(op, session_id="ses_1", issue_id="iss_1", request_id="crq_1", created_at=t0)

    # Wrong hash -> consent_mismatch
    with pytest.raises(ProblemError) as err_hash:
        consent.validate_decision(
            cr,
            "approved",
            "b" * 64,
            at=t0 + timedelta(minutes=5),
            quote_valid_until=op.quote.valid_until,
        )
    assert err_hash.value.code == "consent_mismatch"

    # Past valid_until -> expired
    expired_outcome = consent.validate_decision(
        cr, "approved", cr.quote_hash, at=t0 + timedelta(minutes=31), quote_valid_until=op.quote.valid_until
    )
    assert expired_outcome.expired is True
    assert expired_outcome.request.state == "expired"

    # Valid approval -> approved
    ok = consent.validate_decision(
        cr, "approved", cr.quote_hash, at=t0 + timedelta(minutes=5), quote_valid_until=op.quote.valid_until
    )
    assert ok.expired is False and ok.idempotent is False and ok.request.state == "approved"

    # Same decision again with matching hash -> idempotent
    repeat = consent.validate_decision(
        ok.request, "approved", cr.quote_hash, at=t0 + timedelta(minutes=6), quote_valid_until=op.quote.valid_until
    )
    assert repeat.idempotent is True and repeat.request.state == "approved"

    # Same decision again with mismatched hash -> consent_mismatch (never silently idempotent)
    with pytest.raises(ProblemError) as err_repeat_hash:
        consent.validate_decision(
            ok.request, "approved", "c" * 64, at=t0 + timedelta(minutes=6), quote_valid_until=op.quote.valid_until
        )
    assert err_repeat_hash.value.code == "consent_mismatch"

    # Opposite decision on already approved -> invalid_transition
    with pytest.raises(ProblemError) as err_trans:
        consent.validate_decision(
            ok.request, "declined", cr.quote_hash, at=t0 + timedelta(minutes=6), quote_valid_until=op.quote.valid_until
        )
    assert err_trans.value.code == "invalid_transition"


def test_supersede_marks_old_superseded_and_creates_new_pending() -> None:
    op1 = _sample_operation(op_id="opn_1", charge_minor=1_840_000, quote_hash="1" * 64)
    op2 = _sample_operation(
        op_id="opn_2",
        charge_minor=5_520_000,
        refund_minor=0,
        quote_hash="2" * 64,
        conditions_text="Policy tier: 100%",
    )
    cr1 = consent.create_request(op1, session_id="ses_1", issue_id="iss_1", request_id="crq_1")
    old_superseded, cr2 = consent.supersede(cr1, op2, request_id="crq_2")

    assert old_superseded.state == "superseded"
    assert cr2.state == "pending"
    assert cr2.id == "crq_2"
    assert cr2.quote_hash == "2" * 64
    assert cr2.charge == Money(amount_minor=5_520_000)
    assert "Policy tier: 100%" in cr2.summary_text


def test_quote_valid_until_respects_next_policy_tier_boundary() -> None:
    t0 = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)
    booking = BookingSnapshot(
        ref="TBOH-418230",
        agency_id="agy_mns",
        travellers=["Anil Rao"],
        hotel="Azure Creek Hotel",
        city="Dubai",
        supplier_id="sup_azure_creek",
        nights=3,
        paid=Money(amount_minor=5_520_000),
        check_in=t0 + timedelta(hours=48),
        policy=[
            PolicyTierSnapshot(label="free", from_hours_before=72, charge=Money.zero()),
            PolicyTierSnapshot(label="1 night", from_hours_before=24, charge=Money(amount_minor=1_840_000)),
            PolicyTierSnapshot(label="100%", from_hours_before=0, charge=Money(amount_minor=5_520_000)),
        ],
    )
    # Far from 24h boundary -> capped at +30 min.
    assert _quote_valid_until(booking, t0) == t0 + timedelta(minutes=30)
    # 10 min before 24h boundary -> capped at the 24h boundary!
    near_boundary = booking.check_in - timedelta(hours=24, minutes=10)
    assert _quote_valid_until(booking, near_boundary) == booking.check_in - timedelta(hours=24)


def test_natural_language_decision_matrix() -> None:
    op = _sample_operation(charge_minor=1_840_000)
    cr1 = consent.create_request(op, session_id="ses_1", issue_id="iss_1", request_id="crq_1")
    cr2 = consent.create_request(op, session_id="ses_1", issue_id="iss_2", request_id="crq_2")
    restated = "Booking TBOH-418230 cancellation incurs a charge of ₹18,400 and refunds ₹36,800."

    for yes_phrase in (
        "yes",
        "Yes, go ahead.",
        "Yes, please proceed",
        "Yes, please go ahead",
        "go ahead",
        "go ahead, cancel it",
        "approve",
        "confirm",
        "proceed",
        "Yes, cancel it",
    ):
        assert consent.natural_language_decision(yes_phrase, [cr1], last_assistant_message=restated) == "approved"

    for no_phrase in (
        "no",
        "No, please don't",
        "No, don't cancel it.",
        "decline",
        "stop",
        "cancel that",
        "don't proceed",
    ):
        assert consent.natural_language_decision(no_phrase, [cr1], last_assistant_message=restated) == "declined"

    # Negations, questions, conditionals, wrong amounts, new requests -> ambiguous (None)
    for ambig in (
        "no, go ahead",
        "yes, don't",
        "yes, wait",
        "don't approve",
        "what is the refund amount?",
        "yes, as long as there is no charge",
        "yes, cancel for ₹10,000",
        "can you also check Singapore?",
        "please cancel TBOH-418230",
    ):
        assert consent.natural_language_decision(ambig, [cr1], last_assistant_message=restated) is None

    # Two pending requests -> "yes" decides nothing.
    assert consent.natural_language_decision("yes", [cr1, cr2], last_assistant_message=restated) is None

    # Last assistant message did not restate the amount -> "yes" decides nothing.
    assert consent.natural_language_decision("yes", [cr1], last_assistant_message="Let me know what you think.") is None

    # Zero-charge booking must NOT false-match a '0' inside a booking reference.
    op_zero = _sample_operation(charge_minor=0, refund_minor=5_520_000)
    cr_zero = consent.create_request(op_zero, session_id="ses_1", issue_id="iss_1", request_id="crq_zero")
    assert (
        consent.natural_language_decision(
            "yes", [cr_zero], last_assistant_message="Booking TBOH-418230 cancellation requested."
        )
        is None
    )
    assert (
        consent.natural_language_decision(
            "yes", [cr_zero], last_assistant_message="Booking TBOH-418230 cancellation incurs ₹0 charge."
        )
        == "approved"
    )


# ---------------------------------------------------------------- integration tests


async def test_1_hash_mismatch_409_nothing_executed(api: httpx.AsyncClient) -> None:
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "cm-hash-1"),
    )
    await get_runtime().wait_idle(sid)
    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    cr = view["consent_requests"][0]
    assert any(c["type"] == "max_charge" and c["value"]["amount_minor"] == 1_840_000 for c in cr["conditions_offered"])

    resp = await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr["id"], "quote_hash": "e" * 64, "decision": "approved"},
        headers=_h("priya_mns", "cm-hash-2"),
    )
    assert resp.status_code == 409
    assert resp.json()["code"] == "consent_mismatch"
    assert standin_store().execution_counts == {}


async def test_2_decline_withdraws_and_completes(api: httpx.AsyncClient) -> None:
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "cm-dec-1"),
    )
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    cr = view["consent_requests"][0]

    resp = await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr["id"], "quote_hash": cr["quote_hash"], "decision": "declined"},
        headers=_h("priya_mns", "cm-dec-2"),
    )
    assert resp.status_code == 200 and resp.json()["state"] == "declined"
    await get_runtime().wait_idle(sid)

    final_view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert final_view["operations"][0]["state"] == "withdrawn"
    assert standin_store().execution_counts == {}
    run = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()["run"]
    assert run["status"] == "completed"


async def test_3_requote_across_tier_boundary_supersedes_and_executes_once(api: httpx.AsyncClient) -> None:
    t0 = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)
    with frozen(t0):
        standin_store.cache_clear()
        # TBOH-418230 check_in is t0 + 48h -> currently in '1 night' tier (₹18,400).
        sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
        sent = await api.post(
            f"/assist/sessions/{sid}/messages",
            json={"content": "Please cancel TBOH-418230"},
            headers=_h("priya_mns", "cm-req-1"),
        )
        run_id = sent.json()["run_id"]
        await get_runtime().wait_idle(sid)

        view1 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
        assert len(view1["consent_requests"]) == 1
        cr1 = view1["consent_requests"][0]
        op1 = view1["operations"][0]
        assert cr1["state"] == "pending"
        assert cr1["charge"] == {"amount_minor": 1_840_000, "currency": "INR"}

    # Advance clock past the 24h policy boundary (23h before check-in -> '100%' tier, ₹55,200).
    with frozen(t0 + timedelta(hours=25)):
        resp_old = await api.post(
            f"/assist/sessions/{sid}/consent",
            json={"consent_request_id": cr1["id"], "quote_hash": cr1["quote_hash"], "decision": "approved"},
            headers=_h("priya_mns", "cm-req-2"),
        )
        assert resp_old.status_code == 200
        assert resp_old.json()["state"] in ("expired", "superseded")
        await get_runtime().wait_idle(sid)

        view2 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
        # Nothing executed on the old/expired quote!
        assert standin_store().execution_counts == {}
        assert standin_store().bookings["TBOH-418230"].status == "confirmed"

        crs_by_id = {c["id"]: c for c in view2["consent_requests"]}
        assert crs_by_id[cr1["id"]]["state"] in ("expired", "superseded")

        pending_crs = [c for c in view2["consent_requests"] if c["state"] == "pending"]
        assert len(pending_crs) == 1
        cr2 = pending_crs[0]
        assert cr2["id"] != cr1["id"]
        assert cr2["quote_hash"] != cr1["quote_hash"]
        assert cr2["charge"] == {"amount_minor": 5_520_000, "currency": "INR"}

        # Reply explains what changed (old charge -> new charge and why).
        last_reply = [m["content"] for m in view2["messages"] if m["role"] == "assistant"][-1]
        assert "₹18,400" in last_reply and "₹55,200" in last_reply
        assert "tier" in last_reply.lower() or "expired" in last_reply.lower()

        # Approve the new consent request -> executes once and verifies!
        resp_new = await api.post(
            f"/assist/sessions/{sid}/consent",
            json={"consent_request_id": cr2["id"], "quote_hash": cr2["quote_hash"], "decision": "approved"},
            headers=_h("priya_mns", "cm-req-3"),
        )
        assert resp_new.status_code == 200 and resp_new.json()["state"] == "approved"
        await get_runtime().wait_idle(sid)

        view3 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
        ops_by_id = {o["id"]: o for o in view3["operations"]}
        assert ops_by_id[op1["id"]]["state"] in ("expired", "withdrawn")
        assert ops_by_id[cr2["operation_id"]]["state"] == "verified"
        assert standin_store().execution_counts.get(op1["id"], 0) == 0
        assert standin_store().execution_counts.get(cr2["operation_id"]) == 1
        assert standin_store().bookings["TBOH-418230"].status == "cancelled"

        final_run = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()["run"]
        assert final_run["status"] == "completed"


async def test_4_natural_language_yes_approves_and_executes(api: httpx.AsyncClient) -> None:
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "cm-nl-yes-1"),
    )
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Yes, go ahead."},
        headers=_h("priya_mns", "cm-nl-yes-2"),
    )
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view["consent_requests"][0]["state"] == "approved"
    assert view["operations"][0]["state"] == "verified"
    assert standin_store().bookings["TBOH-418230"].status == "cancelled"
    run = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()["run"]
    assert run["status"] == "completed"


async def test_4b_natural_language_no_declines_and_withdraws(api: httpx.AsyncClient) -> None:
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "cm-nl-no-1"),
    )
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "No"},
        headers=_h("priya_mns", "cm-nl-no-2"),
    )
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view["consent_requests"][0]["state"] == "declined"
    assert view["operations"][0]["state"] == "withdrawn"
    assert standin_store().execution_counts == {}
    run = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()["run"]
    assert run["status"] == "completed"


async def test_5_ambiguous_message_during_consent_wait_keeps_wait_alive(api: httpx.AsyncClient) -> None:
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "cm-wait-1"),
    )
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    # Send an ambiguous / contradictory message during the consent wait.
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "no, go ahead"},
        headers=_h("priya_mns", "cm-wait-2"),
    )
    await get_runtime().wait_idle(sid)

    mid_view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert mid_view["session"]["status"] == "waiting_user"
    assert mid_view["consent_requests"][0]["state"] == "pending"
    assert standin_store().execution_counts == {}
    # User's message is preserved and agent asks them to use the consent card.
    user_texts = [m["content"] for m in mid_view["messages"] if m["role"] == "user"]
    assert "no, go ahead" in user_texts
    last_assistant = [m["content"] for m in mid_view["messages"] if m["role"] == "assistant"][-1]
    assert "consent card" in last_assistant.lower()

    # Approving the preserved wait via consent card still works cleanly!
    cr = mid_view["consent_requests"][0]
    approved = await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr["id"], "quote_hash": cr["quote_hash"], "decision": "approved"},
        headers=_h("priya_mns", "cm-wait-3"),
    )
    assert approved.status_code == 200 and approved.json()["state"] == "approved"
    await get_runtime().wait_idle(sid)

    final_view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert final_view["operations"][0]["state"] == "verified"
    assert standin_store().execution_counts[cr["operation_id"]] == 1
    run = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()["run"]
    assert run["status"] == "completed"


async def test_6_cross_agency_consent_returns_404(api: httpx.AsyncClient) -> None:
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "cm-iso-1"),
    )
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    cr = view["consent_requests"][0]

    # Agency B (arjun_bnr) tries to approve Agency A's consent request -> 404.
    resp = await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr["id"], "quote_hash": cr["quote_hash"], "decision": "approved"},
        headers=_h("arjun_bnr", "cm-iso-2"),
    )
    assert resp.status_code == 404
    assert standin_store().execution_counts == {}


async def test_5b_ambiguous_message_followed_by_clear_yes_approves(api: httpx.AsyncClient) -> None:
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "cm-nl-rec-1"),
    )
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "what is the refund timeline?"},
        headers=_h("priya_mns", "cm-nl-rec-2"),
    )
    await get_runtime().wait_idle(sid)
    assert standin_store().execution_counts == {}

    # After reminder restates the booking and charge, a clear 'yes' approves and executes once.
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Yes, please go ahead"},
        headers=_h("priya_mns", "cm-nl-rec-3"),
    )
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view["consent_requests"][0]["state"] == "approved"
    assert view["operations"][0]["state"] == "verified"
    assert standin_store().execution_counts[view["operations"][0]["id"]] == 1
    run = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()["run"]
    assert run["status"] == "completed"
