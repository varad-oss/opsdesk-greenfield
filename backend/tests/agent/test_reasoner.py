"""Tests for M1-11 Reasoner: deterministic option generators, `reason.rank`, and `explicit_request_first` guardrail."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta

import httpx
import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent import reasoner, registry
from opsdesk.agent.casefile import CaseFile, PrincipalSnapshot
from opsdesk.agent.nodes import NodeHooks
from opsdesk.agent.nodes import reason as reason_node
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.schemas import CaseIssue, IssueEntities, LedgerQuote, LedgerQuoteBreakdown
from opsdesk.agent.standins import (
    AlternativeHotel,
    BookingSnapshot,
    DateChangeAlternative,
    FindAlternativesOutput,
    PolicyTierSnapshot,
    standin_store,
    tools_for_runtime,
)
from opsdesk.agent.testing import store
from opsdesk.ai.public import MissingFixtureError
from opsdesk.core.errors import ProblemError
from opsdesk.core.money import Money
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers
from opsdesk.core.time import now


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


def _make_quote(charge_minor: int, paid_minor: int = 5_520_000) -> LedgerQuote:
    return LedgerQuote(
        id="qte_test_1",
        operation_type="cancel_booking",
        booking_ref="TBOH-418230",
        item_ids=["bki_418230_1"],
        breakdown=LedgerQuoteBreakdown(
            charge=Money(amount_minor=charge_minor),
            refund=Money(amount_minor=max(0, paid_minor - charge_minor)),
            fees=Money.zero(),
        ),
        policy_version="pol_v1",
        policy_tier_label="1 night" if charge_minor > 0 else "free",
        valid_until=now() + timedelta(minutes=30),
        quote_hash="a" * 64,
        created_at=now(),
    )


def _make_state_and_issue(
    *,
    flight_statuses: dict | None = None,
    advisories: list | None = None,
    policy_rules: dict | None = None,
) -> tuple[CaseFile, CaseIssue]:
    issue = CaseIssue(
        id="iss_reason_1",
        session_id="ses_reason_1",
        ordinal=1,
        summary="Cancel booking TBOH-418230",
        intent_code="cancellation",
        explicit_request="cancel_booking",
        entities=IssueEntities(booking_refs=["TBOH-418230"]),
        status="investigating",
    )
    state = CaseFile(
        session_id="ses_reason_1",
        run_id="run_reason_1",
        principal=PrincipalSnapshot.from_principal(DEMO_PRINCIPALS["priya_mns"]),
        issues=[issue],
        booking_ref_by_issue={issue.id: "TBOH-418230"},
        actionable_issue_id=issue.id,
        flight_statuses=flight_statuses or {},
        advisories=advisories or [],
        policy_rules=policy_rules or {},
    )
    return state, issue


def test_f1_generator_produces_three_ordered_options() -> None:
    state, issue = _make_state_and_issue(
        flight_statuses={
            "SI421": {
                "carrier": "SI",
                "number": "421",
                "status": "cancelled",
                "reason": "airspace restriction",
                "rebooking_options": ["SI 421 on 2026-04-20"],
            }
        },
        advisories=[{"id": "adv_dxb", "severity": "critical", "title": "Dubai airspace restriction"}],
        policy_rules={
            "waiver.force_majeure.airspace": {"eligible": True, "requires_evidence": True},
            "retention.date_change.same_rate": {"eligible": True, "same_rate": True},
        },
    )
    quote = _make_quote(1_840_000)
    alts = FindAlternativesOutput(
        booking_ref="TBOH-418230",
        date_change=DateChangeAlternative(
            available=True,
            new_check_in="2026-04-20",
            new_check_out="2026-04-23",
            nights=3,
            same_rate=True,
            price_difference=Money.zero(),
            hotel="Azure Creek Hotel",
        ),
    )

    options = reasoner.generate_cancellation_options(
        state,
        issue=issue,
        booking_ref="TBOH-418230",
        quote=quote,
        alternatives=alts,
    )

    assert [o.kind for o in options] == ["cancel", "waiver_then_cancel", "amend_dates"]
    assert options[0].rank == 1
    assert options[0].is_requested_action is True
    assert options[0].is_retention_offer is False
    assert options[0].charge == Money(amount_minor=1_840_000)
    assert options[0].recommended is False

    assert options[1].rank == 2
    assert options[1].charge == Money.zero()
    assert options[1].recommended is True
    assert options[1].is_retention_offer is False

    assert options[2].rank == 3
    assert options[2].charge == Money.zero()
    assert options[2].is_retention_offer is True
    assert "2026-04-20" in options[2].title


def test_no_waiver_or_retention_when_free_cancellation_or_no_disruption() -> None:
    # Free cancellation (charge == 0): only cancel option is produced.
    state_free, issue_free = _make_state_and_issue(
        flight_statuses={"SI421": {"carrier": "SI", "number": "421", "status": "cancelled"}},
        policy_rules={
            "waiver.force_majeure.airspace": {"eligible": True},
            "retention.date_change.same_rate": {"eligible": True},
        },
    )
    alts = FindAlternativesOutput(
        booking_ref="TBOH-418230",
        date_change=DateChangeAlternative(
            available=True,
            new_check_in="2026-04-20",
            new_check_out="2026-04-23",
            nights=3,
            same_rate=True,
            price_difference=Money.zero(),
            hotel="Azure Creek Hotel",
        ),
    )
    free_opts = reasoner.generate_cancellation_options(
        state_free, issue=issue_free, booking_ref="TBOH-418230", quote=_make_quote(0), alternatives=alts
    )
    assert len(free_opts) == 1
    assert free_opts[0].kind == "cancel" and free_opts[0].recommended is True

    # Paid cancellation with no disruption evidence and no alternatives: only cancel option.
    state_plain, issue_plain = _make_state_and_issue(
        policy_rules={"waiver.force_majeure.airspace": {"eligible": True}},
    )
    plain_opts = reasoner.generate_cancellation_options(
        state_plain, issue=issue_plain, booking_ref="TBOH-418230", quote=_make_quote(1_840_000), alternatives=None
    )
    assert len(plain_opts) == 1
    assert plain_opts[0].kind == "cancel" and plain_opts[0].recommended is True


def test_alternative_hotel_options_included_when_available() -> None:
    state, issue = _make_state_and_issue()
    alts = FindAlternativesOutput(
        booking_ref="TBOH-418230",
        alternative_hotels=[
            AlternativeHotel(
                hotel="Marina View Hotel",
                city="Dubai",
                price_difference=Money(amount_minor=250_000),
                available=True,
            ),
            AlternativeHotel(
                hotel="Sold Out Inn",
                city="Dubai",
                price_difference=Money.zero(),
                available=False,
            ),
        ],
    )
    opts = reasoner.generate_cancellation_options(
        state, issue=issue, booking_ref="TBOH-418230", quote=_make_quote(1_840_000), alternatives=alts
    )
    assert [o.kind for o in opts] == ["cancel", "alternative_hotel"]
    assert opts[1].is_retention_offer is True
    assert opts[1].charge == Money(amount_minor=250_000)


async def test_reason_rank_cannot_reorder_cancel_below_rank_1_or_invent_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state, issue = _make_state_and_issue(
        flight_statuses={"SI421": {"carrier": "SI", "number": "421", "status": "cancelled"}},
        policy_rules={
            "waiver.force_majeure.airspace": {"eligible": True},
            "retention.date_change.same_rate": {"eligible": True},
        },
    )
    quote = _make_quote(1_840_000)
    alts = FindAlternativesOutput(
        booking_ref="TBOH-418230",
        date_change=DateChangeAlternative(
            available=True,
            new_check_in="2026-04-20",
            new_check_out="2026-04-23",
            nights=3,
            same_rate=True,
            price_difference=Money.zero(),
            hotel="Azure Creek Hotel",
        ),
    )
    candidates = reasoner.generate_cancellation_options(
        state, issue=issue, booking_ref="TBOH-418230", quote=quote, alternatives=alts
    )
    cancel_id, waiver_id, amend_id = [o.id for o in candidates]

    class _AdversarialGateway:
        async def structured(self, req: object, schema: object) -> reasoner.ReasonRankOutput:
            # Tries to put retention offer first, invent a bogus option ID, and sneak in an unsupported ₹99,999 note.
            return reasoner.ReasonRankOutput(
                ranked_ids=["rop_invented_999", amend_id, waiver_id, cancel_id],
                recommended_id=waiver_id,
                notes={
                    amend_id: "Pay ₹99,999 extra for VIP suite.",
                    waiver_id: "Request supplier waiver for TBOH-418230.",
                },
            )

    monkeypatch.setattr(reasoner, "get_gateway", lambda: _AdversarialGateway())
    hooks = NodeHooks(emit=lambda _sid, _ev: None, interrupt=lambda _p: None)

    # Stub persistence.upsert_step so this unit test runs without a live DB transaction.
    async def _noop_upsert_step(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(reasoner.persistence, "upsert_step", _noop_upsert_step)

    ranked = await reasoner.rank_options_with_model(state, hooks, issue=issue, options=candidates)
    # Invented ID must be ignored; all 3 deterministic IDs preserved.
    assert set(o.id for o in ranked) == {cancel_id, waiver_id, amend_id}
    assert len(ranked) == 3
    # Unsupported ₹99,999 note must be rejected; grounded note accepted.
    amend_opt = next(o for o in ranked if o.id == amend_id)
    assert "99,999" not in amend_opt.explanation
    waiver_opt = next(o for o in ranked if o.id == waiver_id)
    assert waiver_opt.explanation == "Request supplier waiver for TBOH-418230."

    # Guardrail runs AFTER reason.rank and forces requested cancellation back to rank 1.
    validated = await reasoner.apply_explicit_request_first_guardrail(
        state, hooks, issue=issue, options=ranked, quote=quote
    )
    assert validated[0].id == cancel_id and validated[0].rank == 1
    assert validated[0].charge == Money(amount_minor=1_840_000)

    # Guardrail step recorded in trace with reorder note.
    guardrail_steps = [
        s for s in state.steps if s.kind == "guardrail" and s.name == "cancellation.explicit_request_first"
    ]
    assert len(guardrail_steps) == 1
    assert "reordered" in guardrail_steps[0].summary


async def test_reason_rank_falls_back_gracefully_on_model_error(monkeypatch: pytest.MonkeyPatch) -> None:
    state, issue = _make_state_and_issue(
        flight_statuses={"SI421": {"carrier": "SI", "number": "421", "status": "cancelled"}},
        policy_rules={"waiver.force_majeure.airspace": {"eligible": True}},
    )
    candidates = reasoner.generate_cancellation_options(
        state, issue=issue, booking_ref="TBOH-418230", quote=_make_quote(1_840_000), alternatives=None
    )

    class _FailingGateway:
        async def structured(self, req: object, schema: object) -> reasoner.ReasonRankOutput:
            raise ProblemError("model_unavailable", detail="reasoner down")

    async def _noop_upsert_step(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(reasoner, "get_gateway", lambda: _FailingGateway())
    monkeypatch.setattr(reasoner.persistence, "upsert_step", _noop_upsert_step)
    hooks = NodeHooks(emit=lambda _sid, _ev: None, interrupt=lambda _p: None)

    ranked = await reasoner.rank_options_with_model(state, hooks, issue=issue, options=candidates)
    assert [o.id for o in ranked] == [o.id for o in candidates]
    rank_steps = [s for s in state.steps if s.name == "reason.rank"]
    assert len(rank_steps) == 1 and rank_steps[0].status == "skipped"


async def test_reason_rank_skips_cleanly_on_missing_fixture(monkeypatch: pytest.MonkeyPatch) -> None:
    state, issue = _make_state_and_issue(
        flight_statuses={"SI421": {"carrier": "SI", "number": "421", "status": "cancelled"}},
        policy_rules={"waiver.force_majeure.airspace": {"eligible": True}},
    )
    candidates = reasoner.generate_cancellation_options(
        state, issue=issue, booking_ref="TBOH-418230", quote=_make_quote(1_840_000), alternatives=None
    )

    class _MissingFixtureGateway:
        async def structured(self, req: object, schema: object) -> reasoner.ReasonRankOutput:
            raise MissingFixtureError("no fixture")

    async def _noop_upsert_step(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(reasoner, "get_gateway", lambda: _MissingFixtureGateway())
    monkeypatch.setattr(reasoner.persistence, "upsert_step", _noop_upsert_step)
    hooks = NodeHooks(emit=lambda _sid, _ev: None, interrupt=lambda _p: None)

    ranked = await reasoner.rank_options_with_model(state, hooks, issue=issue, options=candidates)
    assert [o.id for o in ranked] == [o.id for o in candidates]
    assert any(s.name == "reason.rank" and s.status == "skipped" for s in state.steps)


async def test_find_alternatives_enforces_agency_isolation() -> None:
    tools = tools_for_runtime()
    arjun = DEMO_PRINCIPALS["arjun_bnr"]
    priya = DEMO_PRINCIPALS["priya_mns"]

    denied = await registry.execute(
        "travel.find_alternatives",
        {"booking_ref": "TBOH-418230"},
        principal=arjun,
        stage="reason",
        run_id="run_iso_alt",
        tools=tools,
    )
    assert not denied.result.ok and denied.result.error and denied.result.error.code == "not_found"

    allowed = await registry.execute(
        "travel.find_alternatives",
        {"booking_ref": "TBOH-418230", "target_check_in": "2026-04-20"},
        principal=priya,
        stage="reason",
        run_id="run_iso_alt",
        tools=tools,
    )
    assert allowed.result.ok and isinstance(allowed.result.data, FindAlternativesOutput)
    assert allowed.result.data.date_change is not None
    assert allowed.result.data.date_change.new_check_in == "2026-04-20"


async def test_date_change_end_to_end_consent_and_verification(api: httpx.AsyncClient) -> None:
    base = now()
    standin_store().add_booking(
        BookingSnapshot(
            ref="TBOH-501003",
            agency_id="agy_bnr",
            travellers=["Rohan Kulkarni", "Sneha Kulkarni"],
            hotel="Marina Crest Hotel",
            city="Bangkok",
            supplier_id="sup_marina_crest",
            nights=3,
            paid=Money(amount_minor=3_600_000),
            check_in=base + timedelta(hours=168),
            status="confirmed",
            item_ids=["bki_501003_1"],
            policy=[
                PolicyTierSnapshot(label="free", from_hours_before=72, charge=Money.zero()),
                PolicyTierSnapshot(label="100%", from_hours_before=0, charge=Money(amount_minor=3_600_000)),
            ],
        )
    )

    created = await api.post("/assist/sessions", json={}, headers=_h("arjun_bnr"))
    assert created.status_code == 201
    sid = created.json()["id"]

    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Pls shift dates on TBOH ref TBOH-501003 by 2 days later, same 3 nights for Kulkarni pax."},
        headers=_h("arjun_bnr", "dc-1"),
    )
    assert sent.status_code == 202
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("arjun_bnr"))).json()
    assert len(view["issues"]) == 1
    assert view["issues"][0]["intent_code"] == "amendment_dates"
    assert view["issues"][0]["explicit_request"] == "change_dates"
    assert len(view["options"]) == 1
    assert view["options"][0]["kind"] == "amend_dates"
    assert view["options"][0]["is_requested_action"] is True
    assert len(view["consent_requests"]) == 1
    cr = view["consent_requests"][0]

    approved = await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr["id"], "quote_hash": cr["quote_hash"], "decision": "approved"},
        headers=_h("arjun_bnr", "dc-consent"),
    )
    assert approved.status_code == 200
    await get_runtime().wait_idle(sid)

    final_view = (await api.get(f"/assist/sessions/{sid}", headers=_h("arjun_bnr"))).json()
    assert final_view["operations"][0]["type"] == "change_dates"
    assert final_view["operations"][0]["state"] == "verified"
    assert final_view["operations"][0]["external_ref"] == "AMD-501003"
    assert standin_store().bookings["TBOH-501003"].status == "confirmed"
    assert "date change" in final_view["messages"][-1]["content"].lower()

    final_run = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()
    assert final_run["run"]["status"] == "completed"


def test_reason_node_reexports_enforce_requested_cancellation_first() -> None:
    assert reason_node.enforce_requested_cancellation_first is reasoner.enforce_requested_cancellation_first


async def test_reason_rank_budget_exceeded_marks_budget_and_error_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state, issue = _make_state_and_issue(
        flight_statuses={"SI421": {"carrier": "SI", "number": "421", "status": "cancelled"}},
        policy_rules={"waiver.force_majeure.airspace": {"eligible": True}},
    )
    candidates = reasoner.generate_cancellation_options(
        state, issue=issue, booking_ref="TBOH-418230", quote=_make_quote(1_840_000), alternatives=None
    )

    class _BudgetGateway:
        async def structured(self, req: object, schema: object) -> reasoner.ReasonRankOutput:
            raise ProblemError("budget_exceeded", detail="run budget cap reached")

    async def _noop_upsert_step(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(reasoner, "get_gateway", lambda: _BudgetGateway())
    monkeypatch.setattr(reasoner.persistence, "upsert_step", _noop_upsert_step)
    hooks = NodeHooks(emit=lambda _sid, _ev: None, interrupt=lambda _p: None)

    await reasoner.rank_options_with_model(state, hooks, issue=issue, options=candidates)
    assert state.budget.exceeded is True
    rank_steps = [s for s in state.steps if s.name == "reason.rank"]
    assert len(rank_steps) == 1 and rank_steps[0].status == "error"


async def test_reason_rank_accepts_note_referencing_candidate_date(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state, issue = _make_state_and_issue(
        flight_statuses={"SI421": {"carrier": "SI", "number": "421", "status": "cancelled"}},
        policy_rules={
            "waiver.force_majeure.airspace": {"eligible": True},
            "retention.date_change.same_rate": {"eligible": True},
        },
    )
    alts = FindAlternativesOutput(
        booking_ref="TBOH-418230",
        date_change=DateChangeAlternative(
            available=True,
            new_check_in="2026-04-20",
            new_check_out="2026-04-23",
            nights=3,
            same_rate=True,
            price_difference=Money.zero(),
            hotel="Azure Creek Hotel",
        ),
    )
    candidates = reasoner.generate_cancellation_options(
        state, issue=issue, booking_ref="TBOH-418230", quote=_make_quote(1_840_000), alternatives=alts
    )
    amend_id = next(o.id for o in candidates if o.kind == "amend_dates")

    class _DateNoteGateway:
        async def structured(self, req: object, schema: object) -> reasoner.ReasonRankOutput:
            return reasoner.ReasonRankOutput(
                ranked_ids=[o.id for o in candidates],
                notes={amend_id: "Move TBOH-418230 check-in to 2026-04-20 at same rate."},
            )

    async def _noop_upsert_step(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(reasoner, "get_gateway", lambda: _DateNoteGateway())
    monkeypatch.setattr(reasoner.persistence, "upsert_step", _noop_upsert_step)
    hooks = NodeHooks(emit=lambda _sid, _ev: None, interrupt=lambda _p: None)

    ranked = await reasoner.rank_options_with_model(state, hooks, issue=issue, options=candidates)
    amend_opt = next(o for o in ranked if o.id == amend_id)
    assert amend_opt.explanation == "Move TBOH-418230 check-in to 2026-04-20 at same rate."


def test_change_dates_consent_and_conversation_wording() -> None:
    from opsdesk.agent import consent, conversation
    from opsdesk.agent.schemas import LedgerOperation
    from opsdesk.core.types import ActorRef

    issue = CaseIssue(
        id="iss_dc_word",
        session_id="ses_dc_word",
        ordinal=1,
        summary="Change dates on TBOH-501003",
        intent_code="amendment_dates",
        explicit_request="change_dates",
        entities=IssueEntities(booking_refs=["TBOH-501003"]),
        status="investigating",
    )
    quote = LedgerQuote(
        id="qte_dc_1",
        operation_type="change_dates",
        booking_ref="TBOH-501003",
        item_ids=["bki_501003_1"],
        breakdown=LedgerQuoteBreakdown(
            charge=Money.zero(),
            refund=Money.zero(),
            fees=Money.zero(),
        ),
        policy_version="pol_v1",
        policy_tier_label="same-rate date change",
        valid_until=now() + timedelta(minutes=30),
        quote_hash="b" * 64,
        created_at=now(),
    )
    op = LedgerOperation(
        id="op_dc_1",
        session_id="ses_dc_word",
        agency_id="agy_bnr",
        booking_ref="TBOH-501003",
        type="change_dates",
        state="awaiting_consent",
        quote=quote,
        created_by=ActorRef.from_principal(DEMO_PRINCIPALS["arjun_bnr"]).model_dump(),
    )
    cr = consent.create_request(
        op,
        session_id="ses_dc_word",
        issue_id=issue.id,
        request_id="con_dc_1",
    )
    assert "charge ₹0" in cr.summary_text and "refund" not in cr.summary_text.lower()

    state = CaseFile(
        session_id="ses_dc_word",
        run_id="run_dc_word",
        principal=PrincipalSnapshot.from_principal(DEMO_PRINCIPALS["arjun_bnr"]),
        issues=[issue],
        booking_ref_by_issue={issue.id: "TBOH-501003"},
        actionable_issue_id=issue.id,
        operations=[op],
        consent_requests=[cr],
    )

    remind = conversation._render_consent_remind(state)
    assert "date change" in remind.lower() and "cancellation" not in remind.lower()
    requote = conversation._render_requote(state, conversation.ReplyPart(kind="requote", issue_id=issue.id))
    assert "date change" in requote.lower() and "cancellation" not in requote.lower()
    # Natural-language consent must recognize date-change approve/decline phrasing.
    assert (
        consent.natural_language_decision("yes, proceed with the date change", [cr], last_assistant_message=remind)
        == "approved"
    )
    assert (
        consent.natural_language_decision("no, don't change the dates", [cr], last_assistant_message=remind)
        == "declined"
    )


async def test_find_alternatives_clamps_nights_and_verify_updates_check_in() -> None:
    tools = tools_for_runtime()
    priya = DEMO_PRINCIPALS["priya_mns"]

    alt_call = await registry.execute(
        "travel.find_alternatives",
        {"booking_ref": "TBOH-418230", "target_check_in": "2026-05-10", "nights": 0},
        principal=priya,
        stage="reason",
        run_id="run_alt_clamp",
        tools=tools,
    )
    assert alt_call.result.ok and isinstance(alt_call.result.data, FindAlternativesOutput)
    assert alt_call.result.data.date_change is not None
    assert alt_call.result.data.date_change.nights == 1
    assert alt_call.result.data.date_change.new_check_out == "2026-05-11"

    quote_call = await registry.execute(
        "transactions.quote_operation",
        {
            "operation_type": "change_dates",
            "booking_ref": "TBOH-418230",
            "params": {"new_check_in": "2026-05-10", "price_difference_minor": None},
        },
        principal=priya,
        stage="reason",
        run_id="run_alt_clamp",
        tools=tools,
    )
    assert quote_call.result.ok and quote_call.result.data is not None
    assert "same-rate date change" in quote_call.step.sources[0].label
    op = quote_call.result.data.operation

    await registry.execute(
        "transactions.record_consent",
        {
            "operation_id": op.id,
            "consent_request_id": "crq_alt_1",
            "quote_hash": op.quote.quote_hash,
            "decision": "approved",
        },
        principal=priya,
        stage="execute",
        run_id="run_alt_clamp",
        tools=tools,
    )
    await registry.execute(
        "transactions.execute_operation",
        {"operation_id": op.id, "quote_hash": op.quote.quote_hash},
        principal=priya,
        stage="execute",
        run_id="run_alt_clamp",
        tools=tools,
    )
    verify_call = await registry.execute(
        "transactions.verify_operation",
        {"operation_id": op.id},
        principal=priya,
        stage="verify",
        run_id="run_alt_clamp",
        tools=tools,
    )
    assert verify_call.result.ok
    assert standin_store().bookings["TBOH-418230"].check_in.date().isoformat() == "2026-05-10"
    assert standin_store().bookings["TBOH-418230"].status == "confirmed"


def test_a_model_note_with_a_raw_paise_figure_is_not_shown() -> None:
    """Gemini wrote "a 1 night charge of 1840000" on staging: the figure is right, in paise, and unreadable."""
    state, issue = _make_state_and_issue()
    options = reasoner.generate_cancellation_options(
        state, issue=issue, booking_ref="TBOH-418230", quote=_make_quote(1_840_000)
    )

    def safe(note: str) -> bool:
        return reasoner._note_is_safe(state, issue_id=issue.id, candidates=options, note=note)

    assert not safe("Requested cancellation under standard policy incurs a 1 night charge of 1840000.")
    assert safe("Requested cancellation under the standard policy incurs a 1 night charge of ₹18,400.")
    # The next staging run grouped the digits and named the unit instead.
    assert not safe("Requested cancellation under policy with a charge of 1,840,000 minor units.")
    assert not safe("Requests a force-majeure waiver then cancellation at 0 minor units.")
    assert not safe("A 1 night charge of 18,40,000 paise applies.")
    assert safe("Requested cancellation under policy with a charge of INR 18,400.")
