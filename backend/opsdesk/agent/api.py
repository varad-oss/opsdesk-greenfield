"""HTTP routes, mounted under /api/v1 (contract §9.3).

I0/I1 stubs: real shapes, roles and ownership; behaviour replays the canned flagship run (opsdesk.agent.canned).
"""

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import StreamingResponse

from opsdesk.agent import canned
from opsdesk.agent.events import (
    AgentStreamEvent,
    AssistantMessageEvent,
    OperationUpdatedEvent,
    RunCompletedEvent,
    RunEndedData,
    RunStartedData,
    RunStartedEvent,
)
from opsdesk.agent.schemas import (
    AgentMessage,
    AgentRun,
    AgentSession,
    AssistSessionView,
    BulkPlan,
    BulkPlanItem,
    ConsentDecision,
    ConsentRequest,
    CopilotAsk,
    EvalSummary,
    HandoffBrief,
    LedgerOperationHistory,
    MessageAccepted,
    NewAgentMessage,
    NewSession,
    ResolutionOption,
    RunDetail,
    RunStarted,
    RunStatus,
)
from opsdesk.agent.testing import SessionState, store
from opsdesk.core.deps import CurrentPrincipal, require_roles
from opsdesk.core.errors import Problem, ProblemError, not_found
from opsdesk.core.ids import new_id
from opsdesk.core.money import Money
from opsdesk.core.pagination import Page, PageParams, decode_cursor, encode_cursor
from opsdesk.core.tenancy import STAFF_ROLES, Principal
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef


def _problem_doc(title: str) -> dict[str, object]:
    schema = {"$ref": "#/components/schemas/Problem"}
    return {"model": Problem, "description": title, "content": {"application/problem+json": {"schema": schema}}}


# shortcut: same as core.errors.PROBLEM_RESPONSES in M2's open PR #64; switch to it once that merges.
PROBLEM_RESPONSES: dict[int | str, dict[str, object]] = {
    400: _problem_doc("Unreadable request body"),  # core answers 422 after PR #64; drop this then
    401: _problem_doc("Sign in to continue"),
    403: _problem_doc("Your role does not allow this"),
    404: _problem_doc("Not found, or not visible to you"),
    409: _problem_doc("The resource is in a conflicting state"),
    422: _problem_doc("The request is invalid"),
}
router = APIRouter(tags=["agent"], responses=PROBLEM_RESPONSES)

AgencyUser = Annotated[Principal, Depends(require_roles("agency_user"))]
Staff = Annotated[Principal, Depends(require_roles(*STAFF_ROLES))]
Leads = Annotated[Principal, Depends(require_roles("ops_lead", "escalation_manager"))]
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=200)]

STREAM_DELAY_S = 0.25  # pacing of the canned replay so the board fills visibly; tests set 0
STREAM_RETRY_MS = 3000


def _own_session(principal: Principal, session_id: str) -> SessionState:
    state = store().sessions.get(session_id)
    if state is None or state.session.user_id != principal.user_id:
        raise not_found("session")
    return state


def _paged[T](items: list[T], page: PageParams, ident: str = "id") -> Page[T]:
    ordered = sorted(items, key=lambda i: getattr(i, ident), reverse=True)
    if page.cursor:
        after = str(decode_cursor(page.cursor, 1)[0])
        ordered = [i for i in ordered if getattr(i, ident) < after]
    chunk = ordered[: page.limit]
    more = len(ordered) > page.limit
    return Page(items=chunk, next_cursor=encode_cursor(getattr(chunk[-1], ident)) if more and chunk else None)


def _view(state: SessionState) -> AssistSessionView:
    view = state.runs[-1].view if state.runs else None
    return view or AssistSessionView(session=state.session)


# ---------------------------------------------------------------- assistant


@router.post("/assist/sessions", status_code=201)
async def create_session(principal: AgencyUser, body: NewSession | None = None) -> AgentSession:
    assert principal.agency_id and principal.user_id
    session = AgentSession(
        id=new_id("ses"), agency_id=principal.agency_id, user_id=principal.user_id, status="active", created_at=now()
    )
    store().sessions[session.id] = SessionState(session=session)
    return session


@router.get("/assist/sessions")
async def list_sessions(principal: AgencyUser, page: Annotated[PageParams, Query()]) -> Page[AgentSession]:
    mine = [_view(s).session for s in store().sessions.values() if s.session.user_id == principal.user_id]
    return _paged(mine, page)


@router.get("/assist/sessions/{session_id}")
async def get_session(principal: AgencyUser, session_id: str) -> AssistSessionView:
    return _view(_own_session(principal, session_id))


@router.post("/assist/sessions/{session_id}/messages", status_code=202)
async def post_message(
    principal: AgencyUser, session_id: str, body: NewAgentMessage, key: IdempotencyKey
) -> MessageAccepted:
    state = _own_session(principal, session_id)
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
    if not state.runs:
        run = canned.f1_run(state.session, message, run_id, started)
    else:
        run = _acknowledge(state, message, run_id)
    state.runs.append(run)
    state.events.extend(run.events)
    store().runs[run_id] = run
    for brief in run.view.handoffs if run.view else []:
        store().add_brief(brief)
    accepted = MessageAccepted(message=message, run_id=run_id)
    store().accepted_messages[replay_key] = accepted
    return accepted


def _acknowledge(state: SessionState, message: AgentMessage, run_id: str) -> canned.CannedRun:
    """Later messages in the stub: a short reply on top of the previous view."""
    previous = _view(state)
    at = message.created_at + timedelta(seconds=1)
    reply = AgentMessage(
        id=new_id("amsg"),
        session_id=state.session.id,
        role="assistant",
        content="Noted. I have added this to the case; the consent card above is still waiting for your decision.",
        created_at=at,
        run_id=run_id,
    )
    run = AgentRun(
        id=run_id,
        session_id=state.session.id,
        trigger="user_message",
        status="completed",
        stage="done",
        started_at=message.created_at,
        ended_at=at,
    )
    events: list[AgentStreamEvent] = [
        RunStartedEvent(data=RunStartedData(run_id=run_id, trigger="user_message")),
        AssistantMessageEvent(data=reply),
        RunCompletedEvent(data=RunEndedData(run_id=run_id, status="completed", cost=Money.zero())),
    ]
    view = previous.model_copy(update={"messages": [*previous.messages, message, reply]})
    return canned.CannedRun(run=run, events=events, view=view)


def _sse(event: AgentStreamEvent, index: int) -> str:
    return f"id: {index}\nevent: {event.event}\ndata: {event.data.model_dump_json()}\n\n"


async def _replay(events: list[AgentStreamEvent], after: int) -> AsyncIterator[str]:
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
    state = _own_session(principal, session_id)
    return StreamingResponse(_replay(state.events, _last_id(last_event_id)), media_type="text/event-stream")


@router.post("/assist/sessions/{session_id}/consent")
async def record_consent(
    principal: AgencyUser, session_id: str, body: ConsentDecision, key: IdempotencyKey
) -> ConsentRequest:
    state = _own_session(principal, session_id)
    view = _view(state)
    request = next((c for c in view.consent_requests if c.id == body.consent_request_id), None)
    if request is None:
        raise not_found("consent request")
    wanted = "approved" if body.decision == "approved" else "declined"
    if request.state == wanted:
        return request  # same decision again: idempotent
    if request.state != "pending":
        raise ProblemError("invalid_transition", detail=f"The consent request is already {request.state}.")
    if body.quote_hash != request.quote_hash:
        raise ProblemError("consent_mismatch", detail="The quote changed; review the new quote before deciding.")
    decided = request.model_copy(update={"state": wanted})
    view.consent_requests = [decided if c.id == request.id else c for c in view.consent_requests]
    actor = ActorRef.from_principal(principal).model_dump()
    op_state: Literal["consented", "withdrawn"] = "consented" if wanted == "approved" else "withdrawn"
    for i, op in enumerate(view.operations):
        if op.id == request.operation_id:
            updated = op.model_copy(
                update={
                    "state": op_state,
                    "history": [*op.history, LedgerOperationHistory(state=op_state, at=now(), actor=actor)],
                }
            )
            view.operations[i] = updated
            state.events.append(OperationUpdatedEvent(data=updated))
    return decided


# ---------------------------------------------------------------- staff and traces


@router.get("/agent/runs")
async def list_runs(
    _: Staff,
    page: Annotated[PageParams, Query()],
    ticket_id: str | None = None,
    session_id: str | None = None,
    status: RunStatus | None = None,
) -> Page[AgentRun]:
    runs = [
        r.run
        for r in store().runs.values()
        if (ticket_id is None or r.run.ticket_id == ticket_id)
        and (session_id is None or r.run.session_id == session_id)
        and (status is None or r.run.status == status)
    ]
    return _paged(runs, page)


def _visible_run(principal: Principal, run_id: str) -> canned.CannedRun:
    run = store().runs.get(run_id)
    if run is None:
        raise not_found("run")
    if principal.is_staff:
        return run
    if principal.role == "agency_user":
        owner = store().sessions.get(run.run.session_id or "")
        if owner is not None and owner.session.user_id == principal.user_id:
            return run
        raise not_found("run")
    raise ProblemError("forbidden")


@router.get("/agent/runs/{run_id}")
async def get_run(principal: CurrentPrincipal, run_id: str) -> RunDetail:
    run = _visible_run(principal, run_id)
    findings, options = (run.view.findings, run.view.options) if run.view else ([], [])
    detail = RunDetail(run=run.run, steps=run.steps, findings=findings, options=options)
    if principal.is_staff:
        return detail
    # The agency sees what was checked, not model internals or costs.
    return RunDetail(
        run=run.run.model_copy(update={"cost": Money.zero(), "tokens_in": 0, "tokens_out": 0, "model_calls": 0}),
        steps=[s.model_copy(update={"cost": None}) for s in run.steps if s.kind != "llm"],
        findings=detail.findings,
        options=detail.options,
    )


@router.get("/agent/runs/{run_id}/stream", response_class=StreamingResponse, responses=SSE_RESPONSES)
async def run_stream(
    _: Staff,
    run_id: str,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    run = store().runs.get(run_id)
    if run is None:
        raise not_found("run")
    return StreamingResponse(_replay(run.events, _last_id(last_event_id)), media_type="text/event-stream")


@router.get("/agent/tickets/{ticket_id}/brief")
async def get_ticket_brief(_: Staff, ticket_id: str) -> HandoffBrief:
    brief = store().briefs.get(ticket_id)
    if brief is None:
        raise not_found("hand-off brief")
    return brief


@router.post("/agent/tickets/{ticket_id}/copilot")
async def copilot(_: Staff, ticket_id: str, body: CopilotAsk) -> RunStarted:
    started = now()
    run = AgentRun(
        id=new_id("run"),
        ticket_id=ticket_id,
        trigger="copilot",
        status="completed",
        stage="done",
        started_at=started,
        ended_at=started,
    )
    store().runs[run.id] = canned.CannedRun(run=run, events=[])
    return RunStarted(run_id=run.id)


@router.get("/agent/disruptions/{disruption_id}/plan")
async def disruption_plan(_: Leads, disruption_id: str) -> BulkPlan:
    at = now()
    option = ResolutionOption(
        id=new_id("rop"),
        issue_id=new_id("iss"),
        kind="waiver_then_cancel",
        title="Request a force-majeure waiver, then cancel",
        explanation="Travel prevented by the airspace closure.",
        charge=Money.zero(),
        is_requested_action=False,
        is_retention_offer=False,
        recommended=True,
        rank=1,
    )
    return BulkPlan(
        id=new_id("bpl"),
        disruption_id=disruption_id,
        items=[
            BulkPlanItem(
                booking_ref="TBOH-418230",
                agency_id="agy_mns",
                issue="Flight SI 421 cancelled; check-in in 2 days",
                recommended_option=option,
                outreach_draft="Your travellers' flight to Dubai is cancelled. We can request a charge waiver from "
                "the hotel and cancel, or move the stay. Reply to choose.",
            )
        ],
        state="draft",
        created_at=at,
    )


@router.get("/agent/evals/latest")
async def latest_evals(_: Staff) -> EvalSummary:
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
