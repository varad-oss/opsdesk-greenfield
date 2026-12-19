"""Tests for HandoffBrief composition, escalate/route dispatch, triggers, and DB-backed brief API/facade."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent import handoff_composer, nlu, public
from opsdesk.agent.casefile import CaseFile, PrincipalSnapshot
from opsdesk.agent.nodes import NodeHooks, handoff, investigate, reason
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.schemas import CaseIssue, Finding, IssueEntities
from opsdesk.agent.standins import standin_store, tools_for_runtime
from opsdesk.agent.testing import store
from opsdesk.ai.public import ModelResponse
from opsdesk.core.errors import ProblemError
from opsdesk.core.money import Money
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers
from opsdesk.core.time import now
from opsdesk.core.tools import ToolContext, ToolResult
from opsdesk.core.types import SourceRef

F1_MESSAGE = (
    "Hi, Mr & Mrs Rao were flying BOM-DXB on SkyIndus SI 421 but the airline cancelled it because of the airspace "
    "closure, notice attached. Please cancel their Dubai hotel without charges. "
    "Also the Kapoor refund for Phuket still hasn't come, it's been 9 days. "
    "And can you check the Singapore booking for Ms Iyer next month is reconfirmed?"
)


def h(user: str, key: str | None = None) -> dict[str, str]:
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


async def _start_session_and_send(
    api: httpx.AsyncClient,
    content: str,
    *,
    user: str = "priya_mns",
    key: str = "k-1",
) -> tuple[str, str]:
    created = await api.post("/assist/sessions", json={}, headers=h(user))
    assert created.status_code == 201, created.text
    session_id = created.json()["id"]
    sent = await api.post(
        f"/assist/sessions/{session_id}/messages",
        json={"content": content},
        headers=h(user, key),
    )
    assert sent.status_code == 202, sent.text
    await get_runtime().wait_idle(session_id)
    return session_id, sent.json()["run_id"]


async def test_f1_refund_brief_has_all_sections_and_routes_ticket(api: httpx.AsyncClient) -> None:
    # Arrange two real prior tickets for TBOH-415907 so resolve_context surfaces them in the brief.
    prior_numbers: list[str] = []
    for idx, title in enumerate(("Earlier Kapoor refund follow-up", "Initial Kapoor cancellation"), start=1):
        created_tkt = await api.post(
            "/tickets",
            json={
                "agency_id": "agy_mns",
                "requester_id": "usr_priya_mns",
                "created_via": "portal",
                "title": title,
                "description": title,
                "booking_ref": "TBOH-415907",
            },
            headers=h("priya_mns", f"prior-tkt-{idx}"),
        )
        assert created_tkt.status_code == 201, created_tkt.text
        prior_numbers.append(created_tkt.json()["ticket_number"])

    session_id, run_id = await _start_session_and_send(api, F1_MESSAGE)
    view = (await api.get(f"/assist/sessions/{session_id}", headers=h("priya_mns"))).json()

    assert len(view["handoffs"]) >= 1
    refund_brief = next(b for b in view["handoffs"] if b["intent"] == "refund_status")
    ticket_id = refund_brief["ticket_id"]
    assert ticket_id.startswith("tkt_")

    # Every HandoffBrief section must be non-empty and accurately populated.
    assert refund_brief["bookings"] == ["TBOH-415907"]
    assert refund_brief["evidence"], "evidence should not be empty"
    assert refund_brief["sources_checked"], "sources_checked should not be empty"
    assert refund_brief["policies"], "policies should not be empty"
    assert any("refund.sla.days" in p for p in refund_brief["policies"])
    assert refund_brief["calculations"], "calculations should not be empty"
    assert refund_brief["actions_taken"], "actions_taken should not be empty"
    assert refund_brief["current_state"]
    assert refund_brief["unresolved"]
    assert refund_brief["recommended_next_steps"]
    assert 0.0 < refund_brief["confidence"] <= 1.0

    # Check exact refund figures, SLA comparison, prior tickets, and supplier silence.
    calc_by_label = {c["label"]: c for c in refund_brief["calculations"]}
    assert calc_by_label["Refund amount"]["value"] == {"amount_minor": 4_275_000, "currency": "INR"}
    assert "RF-77120" in calc_by_label["Refund amount"]["basis"]
    assert "9 days" in str(calc_by_label["Refund SLA ageing"]["value"])
    assert "7-day" in str(calc_by_label["Refund SLA ageing"]["value"])
    for num in prior_numbers:
        assert num in refund_brief["current_state"]
    evidence_refs = {s["ref"] for s in refund_brief["evidence"]}
    assert all(num in evidence_refs for num in prior_numbers)

    # Verify the ticket was routed or escalated in the trace and GET /agent/runs?ticket_id= finds the run.
    detail = (await api.get(f"/agent/runs/{run_id}", headers=h("anita"))).json()
    dispatch_steps = [s for s in detail["steps"] if s["name"] in ("cases.route_ticket", "cases.escalate_ticket")]
    assert dispatch_steps, f"expected route or escalate step, got {[s['name'] for s in detail['steps']]}"
    assert any(s["status"] == "ok" for s in dispatch_steps)

    runs_for_ticket = (await api.get(f"/agent/runs?ticket_id={ticket_id}", headers=h("anita"))).json()["items"]
    assert any(r["id"] == run_id for r in runs_for_ticket)


async def test_brief_endpoint_permissions_and_db_backed_public_facade(api: httpx.AsyncClient) -> None:
    session_id, _ = await _start_session_and_send(api, "Where is our Kapoor refund RF-77120?")
    view = (await api.get(f"/assist/sessions/{session_id}", headers=h("priya_mns"))).json()
    ticket_id = view["handoffs"][0]["ticket_id"]

    # Clear in-memory test store to prove both HTTP endpoint and public.get_brief read from Postgres.
    store.cache_clear()

    staff_resp = await api.get(f"/agent/tickets/{ticket_id}/brief", headers=h("esha"))
    assert staff_resp.status_code == 200
    assert staff_resp.json()["ticket_id"] == ticket_id
    assert staff_resp.json()["bookings"] == ["TBOH-415907"]

    agency_resp = await api.get(f"/agent/tickets/{ticket_id}/brief", headers=h("priya_mns"))
    assert agency_resp.status_code == 403

    missing_resp = await api.get("/agent/tickets/tkt_does_not_exist/brief", headers=h("esha"))
    assert missing_resp.status_code == 404

    facade_brief = await public.get_brief(ticket_id)
    assert facade_brief is not None
    assert facade_brief.ticket_id == ticket_id
    assert facade_brief.bookings == ["TBOH-415907"]
    assert await public.get_brief("tkt_does_not_exist") is None


async def test_trigger_budget_exceeded_hands_off_with_reason(
    api: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class BudgetExceededGateway:
        async def structured(self, request: Any, output_model: Any) -> Any:
            raise ProblemError("budget_exceeded", detail="Run budget cap hit")

        async def complete(self, request: Any) -> Any:
            raise ProblemError("budget_exceeded", detail="Run budget cap hit")

    gw = BudgetExceededGateway()
    monkeypatch.setattr(nlu, "get_gateway", lambda: gw)
    monkeypatch.setattr(handoff_composer, "get_gateway", lambda: gw)

    session_id, run_id = await _start_session_and_send(api, "Please cancel TBOH-418230")
    view = (await api.get(f"/assist/sessions/{session_id}", headers=h("priya_mns"))).json()
    assert len(view["handoffs"]) == 1
    brief = view["handoffs"][0]
    assert "budget" in brief["current_state"].lower()

    detail = (await api.get(f"/agent/runs/{run_id}", headers=h("anita"))).json()
    trigger_steps = [s for s in detail["steps"] if s["name"] == "handoff_trigger"]
    assert any("budget_exceeded" in s["summary"] for s in trigger_steps)


async def test_trigger_wall_clock_timeout_hands_off_with_reason(
    api: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(handoff_composer, "RUN_WALL_CLOCK_LIMIT_S", -1.0)

    session_id, run_id = await _start_session_and_send(api, "Please cancel TBOH-418230")
    view = (await api.get(f"/assist/sessions/{session_id}", headers=h("priya_mns"))).json()
    assert len(view["handoffs"]) == 1
    brief = view["handoffs"][0]
    assert "wall-clock" in brief["current_state"].lower()

    detail = (await api.get(f"/agent/runs/{run_id}", headers=h("anita"))).json()
    trigger_steps = [s for s in detail["steps"] if s["name"] == "handoff_trigger"]
    assert any("wall_clock_timeout" in s["summary"] for s in trigger_steps)


async def test_trigger_repeated_tool_failure_hands_off_and_escalates(
    api: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_tools = dict(tools_for_runtime())
    fail_spec = real_tools["travel.get_cancellation_policy"]

    async def always_fail(ctx: ToolContext, data: Any) -> ToolResult[Any]:
        del data
        return ToolResult(
            ok=False,
            error=ProblemError("upstream_unavailable", detail="Supplier policy endpoint down").to_problem(),
            as_of=ctx.now,
            summary="Supplier policy endpoint down",
        )

    broken_tools = dict(real_tools)
    broken_tools["travel.get_cancellation_policy"] = fail_spec.model_copy(update={"handler": always_fail})
    monkeypatch.setattr(investigate, "tools_for_runtime", lambda: broken_tools)

    # Create a real session so persistence & ticket escalation work end to end.
    created = await api.post("/assist/sessions", json={}, headers=h("priya_mns"))
    session_id = created.json()["id"]
    run_id = "run_test_tool_fail"
    principal = DEMO_PRINCIPALS["priya_mns"]

    from opsdesk.agent import persistence
    from opsdesk.agent.casefile import PlanStep
    from opsdesk.agent.schemas import AgentRun

    await persistence.upsert_run(
        principal,
        AgentRun(
            id=run_id,
            session_id=session_id,
            trigger="user_message",
            status="running",
            stage="investigate",
            started_at=now(),
        ),
    )

    issue = CaseIssue(
        id="iss_tf_1",
        session_id=session_id,
        ordinal=1,
        summary="Cancel TBOH-418230",
        intent_code="cancellation",
        explicit_request="cancel_booking",
        entities=IssueEntities(booking_refs=["TBOH-418230"]),
        status="open",
    )
    state = CaseFile(
        session_id=session_id,
        run_id=run_id,
        principal=PrincipalSnapshot.from_principal(principal),
        issues=[issue],
        booking_ref_by_issue={issue.id: "TBOH-418230"},
        plan=[
            PlanStep(
                id="iss_tf_1:pol_1",
                step_key="pol_1",
                issue_id=issue.id,
                playbook_id="cancellation",
                playbook_version="1.0.0",
                tool="travel.get_cancellation_policy",
                args={"booking_ref": "TBOH-418230"},
            ),
            PlanStep(
                id="iss_tf_1:pol_2",
                step_key="pol_2",
                issue_id=issue.id,
                playbook_id="cancellation",
                playbook_version="1.0.0",
                tool="travel.get_cancellation_policy",
                args={"booking_ref": "TBOH-418230"},
            ),
        ],
    )
    hooks = NodeHooks(emit=lambda _sid, _ev: None, interrupt=lambda _v: None)
    state = await investigate.run(state, hooks)
    assert state.route == "handoff"
    assert state.handoff_trigger == "repeated_tool_failure"

    state = await handoff.run(state, hooks)
    assert len(state.handoffs) == 1
    assert "failed twice" in state.handoffs[0].current_state.lower()
    assert any(s.name == "handoff_trigger" and "repeated_tool_failure" in s.summary for s in state.steps)
    assert any(s.name == "cases.escalate_ticket" and s.status == "ok" for s in state.steps)


async def test_trigger_supplier_silence_records_reason_in_brief_and_trace(api: httpx.AsyncClient) -> None:
    session_id, run_id = await _start_session_and_send(api, "Where is our Kapoor refund RF-77120?")
    view = (await api.get(f"/assist/sessions/{session_id}", headers=h("priya_mns"))).json()
    brief = view["handoffs"][0]
    assert "144" in brief["current_state"] or any("144" in str(c["value"]) for c in brief["calculations"])

    detail = (await api.get(f"/agent/runs/{run_id}", headers=h("anita"))).json()
    assert any(s["name"] == "handoff_trigger" and "supplier_silence" in s["summary"] for s in detail["steps"])


async def test_trigger_low_confidence_and_policy_outside_authority_escalate(api: httpx.AsyncClient) -> None:
    created = await api.post("/assist/sessions", json={}, headers=h("priya_mns"))
    session_id = created.json()["id"]
    run_id = "run_test_conf_pol"
    principal = DEMO_PRINCIPALS["priya_mns"]

    from opsdesk.agent import persistence
    from opsdesk.agent.schemas import AgentRun

    await persistence.upsert_run(
        principal,
        AgentRun(
            id=run_id,
            session_id=session_id,
            trigger="user_message",
            status="running",
            stage="reason",
            started_at=now(),
        ),
    )

    iss_low = CaseIssue(
        id="iss_low",
        session_id=session_id,
        ordinal=1,
        summary="Cancel TBOH-418230",
        intent_code="cancellation",
        explicit_request="cancel_booking",
        entities=IssueEntities(booking_refs=["TBOH-418230"]),
        status="open",
    )
    iss_pol = CaseIssue(
        id="iss_pol",
        session_id=session_id,
        ordinal=2,
        summary="Waiver request for TBOH-415907",
        intent_code="cancellation",
        explicit_request="apply_waiver",
        entities=IssueEntities(booking_refs=["TBOH-415907"]),
        status="open",
    )
    state = CaseFile(
        session_id=session_id,
        run_id=run_id,
        principal=PrincipalSnapshot.from_principal(principal),
        issues=[iss_low, iss_pol],
        booking_ref_by_issue={iss_low.id: "TBOH-418230", iss_pol.id: "TBOH-415907"},
        findings=[
            Finding(
                id="fnd_low",
                issue_id=iss_low.id,
                claim="Uncertain match for TBOH-418230",
                source=SourceRef(kind="booking_system", ref="TBOH-418230", label="Booking", as_of=now()),
                authority_rank=2,
                confidence=0.35,
            )
        ],
    )
    hooks = NodeHooks(emit=lambda _sid, _ev: None, interrupt=lambda _v: None)
    state = await reason.run(state, hooks)
    assert state.trigger_by_issue[iss_low.id] == "low_confidence"
    assert state.trigger_by_issue[iss_pol.id] == "policy_outside_authority"

    state = await handoff.run(state, hooks)
    assert len(state.handoffs) == 2
    escalations = [s for s in state.steps if s.name == "cases.escalate_ticket" and s.status == "ok"]
    assert len(escalations) == 2


async def test_handoff_summarize_hallucinated_number_falls_back_to_template(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class HallucinatingGateway:
        async def complete(self, request: Any) -> ModelResponse:
            return ModelResponse(
                text="Escalate this ticket for ₹99,999 refund approval.",
                model="test-fast",
                tokens_in=20,
                tokens_out=12,
                cost=Money(amount_minor=1),
                latency_ms=5,
            )

    monkeypatch.setattr(handoff_composer, "get_gateway", lambda: HallucinatingGateway())
    principal = DEMO_PRINCIPALS["priya_mns"]
    issue = CaseIssue(
        id="iss_hal",
        session_id="ses_hal",
        ordinal=1,
        summary="Refund chase",
        intent_code="refund_status",
        explicit_request="refund_chase",
        entities=IssueEntities(booking_refs=["TBOH-415907"]),
        status="open",
    )
    state = CaseFile(
        session_id="ses_hal",
        run_id="run_hal",
        principal=PrincipalSnapshot.from_principal(principal),
        issues=[issue],
        booking_ref_by_issue={issue.id: "TBOH-415907"},
    )
    hooks = NodeHooks(emit=lambda _sid, _ev: None, interrupt=lambda _v: None)
    # Stub persistence.upsert_step since ses_hal is not in DB.
    from unittest.mock import AsyncMock, patch

    with patch("opsdesk.agent.persistence.upsert_step", new=AsyncMock()):
        draft = await handoff_composer.compose_brief_with_summary(
            state,
            hooks,
            issue=issue,
            reason="Refund overdue beyond SLA.",
            stage="handoff",
            trigger_kind="supplier_silence",
        )

    assert "99,999" not in draft.current_state
    assert "Refund overdue beyond SLA." in draft.current_state
    assert any(s.name == "brief_claim_verifier" and s.status == "error" for s in state.steps)
    assert any(s.name == "brief_claim_verifier" and "template fallback" in s.summary for s in state.steps)


async def test_handoff_skips_already_resolved_issues_and_handles_escalate_forbidden_fallback(
    api: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_tools = dict(tools_for_runtime())
    esc_spec = real_tools["cases.escalate_ticket"]

    async def forbid_escalate(ctx: ToolContext, data: Any) -> ToolResult[Any]:
        del data
        return ToolResult(
            ok=False,
            error=ProblemError("forbidden", detail="Role cannot escalate").to_problem(),
            as_of=ctx.now,
            summary="Role cannot escalate",
        )

    patched_tools = dict(real_tools)
    patched_tools["cases.escalate_ticket"] = esc_spec.model_copy(update={"handler": forbid_escalate})
    monkeypatch.setattr(handoff, "tools_for_runtime", lambda: patched_tools)

    created = await api.post("/assist/sessions", json={}, headers=h("priya_mns"))
    session_id = created.json()["id"]
    run_id = "run_test_fb_skip"
    principal = DEMO_PRINCIPALS["priya_mns"]

    from opsdesk.agent import persistence
    from opsdesk.agent.schemas import AgentRun

    await persistence.upsert_run(
        principal,
        AgentRun(
            id=run_id,
            session_id=session_id,
            trigger="user_message",
            status="running",
            stage="handoff",
            started_at=now(),
        ),
    )

    resolved_issue = CaseIssue(
        id="iss_res_1",
        session_id=session_id,
        ordinal=1,
        summary="Reconfirm TBOH-421664",
        intent_code="reconfirmation",
        explicit_request="information",
        entities=IssueEntities(booking_refs=["TBOH-421664"]),
        status="resolved",
    )
    escalate_issue = CaseIssue(
        id="iss_esc_2",
        session_id=session_id,
        ordinal=2,
        summary="Waiver for TBOH-418230",
        intent_code="cancellation",
        explicit_request="apply_waiver",
        entities=IssueEntities(booking_refs=["TBOH-418230"]),
        status="open",
    )
    state = CaseFile(
        session_id=session_id,
        run_id=run_id,
        principal=PrincipalSnapshot.from_principal(principal),
        issues=[resolved_issue, escalate_issue],
        bookings={"TBOH-418230": standin_store().bookings["TBOH-418230"]},
        booking_ref_by_issue={resolved_issue.id: "TBOH-421664", escalate_issue.id: "TBOH-418230"},
        trigger_by_issue={escalate_issue.id: "policy_outside_authority"},
        handoff_reasons_by_issue={escalate_issue.id: "Policy outside automated authority for TBOH-418230."},
    )
    hooks = NodeHooks(emit=lambda _sid, _ev: None, interrupt=lambda _v: None)
    state = await handoff.run(state, hooks)

    # Resolved issue must stay resolved; only the waiver issue gets a brief.
    assert resolved_issue.status == "resolved"
    assert escalate_issue.status == "handed_off"
    assert len(state.handoffs) == 1
    assert state.handoffs[0].bookings == ["TBOH-418230"]

    # Escalation returned forbidden -> logged fallback decision and called cases.route_ticket.
    assert any(s.name == "handoff_dispatch_fallback" for s in state.steps)
    assert any(s.name == "cases.route_ticket" and s.status == "ok" for s in state.steps)
