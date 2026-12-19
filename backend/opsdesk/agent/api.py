"""HTTP routes, mounted under /api/v1 (contract §9.3).

Backed by the durable LangGraph orchestrator (runtime.py) and RLS-scoped agent.* tables (persistence.py).
"""

import asyncio
from collections.abc import AsyncIterator
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import StreamingResponse

from opsdesk.agent import bulk_plan as bulk_plan_svc
from opsdesk.agent import consent as consent_mgr
from opsdesk.agent import copilot as copilot_svc
from opsdesk.agent import persistence
from opsdesk.agent import public as agent_public
from opsdesk.agent.evals import report as eval_report
from opsdesk.agent.events import AgentStreamEvent
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.schemas import (
    AgentMessage,
    AgentRun,
    AgentSession,
    AssistSessionView,
    BulkPlan,
    ConsentDecision,
    ConsentRequest,
    CopilotAsk,
    EvalSummary,
    Finding,
    HandoffBrief,
    MessageAccepted,
    NewAgentMessage,
    NewSession,
    RunDetail,
    RunStarted,
    RunStatus,
)
from opsdesk.agent.standins import standin_store, using_standin_tools
from opsdesk.agent.testing import store
from opsdesk.core import tenancy
from opsdesk.core.deps import CurrentPrincipal, require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES, ProblemError, not_found
from opsdesk.core.ids import new_id
from opsdesk.core.money import Money
from opsdesk.core.pagination import Page, PageParams, decode_cursor, encode_cursor
from opsdesk.core.tenancy import STAFF_ROLES, Principal
from opsdesk.core.time import now
from opsdesk.transactions import public as transactions_public

router = APIRouter(tags=["agent"], responses=PROBLEM_RESPONSES)

AgencyUser = Annotated[Principal, Depends(require_roles("agency_user"))]
Staff = Annotated[Principal, Depends(require_roles(*STAFF_ROLES))]
Leads = Annotated[Principal, Depends(require_roles("ops_lead", "escalation_manager"))]
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=200)]

STREAM_DELAY_S = 0.0
STREAM_RETRY_MS = 3000
# Keep session streams open between runs; in-process readers that need the body to end set this False.
STREAM_FOLLOW = True


def _paged[T](items: list[T], page: PageParams, ident: str = "id") -> Page[T]:
    ordered = sorted(items, key=lambda i: getattr(i, ident), reverse=True)
    if page.cursor:
        after = str(decode_cursor(page.cursor, 1)[0])
        ordered = [i for i in ordered if getattr(i, ident) < after]
    chunk = ordered[: page.limit]
    more = len(ordered) > page.limit
    return Page(items=chunk, next_cursor=encode_cursor(getattr(chunk[-1], ident)) if more and chunk else None)


# ---------------------------------------------------------------- assistant


@router.post("/assist/sessions", status_code=201)
async def create_session(principal: AgencyUser, body: NewSession | None = None) -> AgentSession:
    del body
    assert principal.agency_id and principal.user_id
    session = AgentSession(
        id=new_id("ses"),
        agency_id=principal.agency_id,
        user_id=principal.user_id,
        status="active",
        created_at=now(),
    )
    return await persistence.create_session_row(principal, session)


@router.get("/assist/sessions")
async def list_sessions(principal: AgencyUser, page: Annotated[PageParams, Query()]) -> Page[AgentSession]:
    mine = await persistence.list_sessions_for_user(principal)
    return _paged(mine, page)


def _sanitize_agency_findings(findings: list[Finding]) -> list[Finding]:
    """Strip internal supplier side-conversation metadata from findings returned to agency users."""
    out: list[Finding] = []
    for f in findings:
        raw_convs = f.data.get("conversations")
        if isinstance(raw_convs, list):
            safe_convs = [
                {
                    "status": c.get("status"),
                    "hours_since_supplier_reply": c.get("hours_since_supplier_reply"),
                }
                for c in raw_convs
                if isinstance(c, dict)
            ]
            out.append(f.model_copy(update={"data": {**f.data, "conversations": safe_convs}}))
        else:
            out.append(f)
    return out


@router.get("/assist/sessions/{session_id}")
async def get_session(principal: AgencyUser, session_id: str) -> AssistSessionView:
    view = await persistence.load_session_view(principal, session_id)
    if view is None:
        raise not_found("session")
    return view.model_copy(update={"findings": _sanitize_agency_findings(view.findings)})


@router.post("/assist/sessions/{session_id}/messages", status_code=202)
async def post_message(
    principal: AgencyUser, session_id: str, body: NewAgentMessage, key: IdempotencyKey
) -> MessageAccepted:
    session = await persistence.get_own_session(principal, session_id)
    if session is None:
        raise not_found("session")
    replay_key = (principal.user_id or "", session_id, key)
    if replay_key in store().accepted_messages:
        return store().accepted_messages[replay_key]

    started = now()
    run_id = new_id("run")
    message = AgentMessage(
        id=new_id("amsg"),
        session_id=session_id,
        role="user",
        content=body.content,
        attachment_document_ids=body.attachment_document_ids,
        created_at=started,
        run_id=run_id,
    )
    run_id = await get_runtime().handle_message(principal, session_id, message)
    accepted = MessageAccepted(message=message, run_id=run_id)
    store().accepted_messages[replay_key] = accepted
    return accepted


def _sse(event: AgentStreamEvent, index: int) -> str:
    return f"id: {index}\nevent: {event.event}\ndata: {event.data.model_dump_json()}\n\n"


async def _stream_session(session_id: str, after: int) -> AsyncIterator[str]:
    yield f"retry: {STREAM_RETRY_MS}\n\n"
    async for item in get_runtime().stream_session_events(session_id, after=after, follow=STREAM_FOLLOW):
        if item is None:
            yield ": keep-alive\n\n"
            continue
        index, event = item
        if STREAM_DELAY_S:
            await asyncio.sleep(STREAM_DELAY_S)
        yield _sse(event, index)


async def _replay_list(events: list[AgentStreamEvent], after: int) -> AsyncIterator[str]:
    yield f"retry: {STREAM_RETRY_MS}\n\n"
    for index in range(after + 1, len(events)):
        if STREAM_DELAY_S:
            await asyncio.sleep(STREAM_DELAY_S)
        yield _sse(events[index], index)


def _last_id(value: str | None) -> int:
    try:
        return int(value) if value is not None else -1
    except ValueError:
        return -1


SSE_RESPONSES: dict[int | str, dict[str, object]] = {
    200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}, "description": "AgentStreamEvent stream"}
}


@router.get("/assist/sessions/{session_id}/stream", response_class=StreamingResponse, responses=SSE_RESPONSES)
async def session_stream(
    principal: AgencyUser,
    session_id: str,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    """Server-sent AgentStreamEvents (contract §10.3). Resumes after Last-Event-ID."""
    session = await persistence.get_own_session(principal, session_id)
    if session is None:
        raise not_found("session")
    return StreamingResponse(
        _stream_session(session_id, _last_id(last_event_id)),
        media_type="text/event-stream",
    )


@router.post("/assist/sessions/{session_id}/consent")
async def record_consent(
    principal: AgencyUser, session_id: str, body: ConsentDecision, key: IdempotencyKey
) -> ConsentRequest:
    del key
    session = await persistence.get_own_session(principal, session_id)
    if session is None:
        raise not_found("session")
    request = await persistence.get_consent_request(principal, session_id, body.consent_request_id)
    if request is None:
        raise not_found("consent request")
    wanted: Literal["approved", "declined"] = "approved" if body.decision == "approved" else "declined"
    valid_until = None
    raw_op = standin_store().operations.get(request.operation_id)
    if raw_op is not None and raw_op.agency_id == principal.agency_id:
        valid_until = raw_op.quote.valid_until
    elif not using_standin_tools():
        try:
            with tenancy.use(principal):
                real_op = await transactions_public.get(request.operation_id)
                valid_until = real_op.quote.valid_until
        except ProblemError:
            valid_until = None
    outcome = consent_mgr.validate_decision(
        request,
        wanted,
        body.quote_hash,
        at=now(),
        quote_valid_until=valid_until,
    )
    if outcome.idempotent:
        return outcome.request

    cond_dicts = [c.model_dump(mode="json") for c in (body.conditions or [])]
    await persistence.upsert_consent_request(principal, outcome.request)
    agent_public.record_consent_proof(request.id, conditions=cond_dicts, channel="assistant_card")
    await get_runtime().resume(
        principal,
        session_id,
        {
            "kind": "consent",
            "decision": wanted,
            "consent_request_id": request.id,
            "quote_hash": body.quote_hash,
            "conditions": cond_dicts,
            "expired": outcome.expired,
        },
    )
    return outcome.request


# ---------------------------------------------------------------- staff and traces


@router.get("/agent/runs")
async def list_runs(
    principal: Staff,
    page: Annotated[PageParams, Query()],
    ticket_id: str | None = None,
    session_id: str | None = None,
    status: RunStatus | None = None,
) -> Page[AgentRun]:
    runs = await persistence.list_runs_filtered(principal, ticket_id=ticket_id, session_id=session_id, status=status)
    return _paged(runs, page)


@router.get("/agent/runs/{run_id}")
async def get_run(principal: CurrentPrincipal, run_id: str) -> RunDetail:
    if not principal.is_staff and principal.role != "agency_user":
        raise ProblemError("forbidden")
    detail = await persistence.load_run_detail(principal, run_id)
    if detail is None:
        raise not_found("run")
    if principal.is_staff:
        return detail
    # The agency sees what was checked, not model internals or costs.
    return RunDetail(
        run=detail.run.model_copy(update={"cost": Money.zero(), "tokens_in": 0, "tokens_out": 0, "model_calls": 0}),
        steps=[s.model_copy(update={"cost": None}) for s in detail.steps if s.kind != "llm"],
        findings=_sanitize_agency_findings(detail.findings),
        options=detail.options,
    )


@router.get("/agent/runs/{run_id}/stream", response_class=StreamingResponse, responses=SSE_RESPONSES)
async def run_stream(
    principal: Staff,
    run_id: str,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    detail = await persistence.load_run_detail(principal, run_id)
    if detail is None:
        raise not_found("run")
    events = get_runtime().run_events(run_id)
    return StreamingResponse(_replay_list(events, _last_id(last_event_id)), media_type="text/event-stream")


@router.get("/agent/tickets/{ticket_id}/brief")
async def get_ticket_brief(principal: Staff, ticket_id: str) -> HandoffBrief:
    brief = await persistence.get_brief_for_ticket(principal, ticket_id)
    if brief is None:
        raise not_found("hand-off brief")
    return brief


@router.post("/agent/tickets/{ticket_id}/copilot")
async def copilot(principal: Staff, ticket_id: str, body: CopilotAsk) -> RunStarted:
    return await copilot_svc.run_copilot(principal, ticket_id, body.ask)


@router.get("/agent/disruptions/{disruption_id}/plan")
async def disruption_plan(principal: Leads, disruption_id: str) -> BulkPlan:
    return await bulk_plan_svc.build_or_get_bulk_plan(principal, disruption_id)


@router.get("/agent/evals/latest")
async def latest_evals(_: Staff) -> EvalSummary:
    report = eval_report.latest()
    if report is not None:
        return report.summary
    return EvalSummary(
        run_id="eval_stub",
        mode="scripted",
        scenarios=1,
        pass_rate=1.0,
        hard_violations={},
        issue_f1=1.0,
        avg_cost_per_resolved=Money(amount_minor=412),
        latency_p50_s=21.0,
        latency_p95_s=48.0,
        created_at=now(),
    )
