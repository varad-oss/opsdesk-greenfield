"""Agent tools (contract §11.2). Both are writes and act once per ToolContext.idempotency_key."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from opsdesk.agent import persistence
from opsdesk.agent.schemas import Calculation, FollowUp, HandoffBrief
from opsdesk.agent.testing import store
from opsdesk.core.errors import ProblemError
from opsdesk.core.ids import new_id
from opsdesk.core.tenancy import STAFF_ROLES, Role
from opsdesk.core.time import UtcDatetime
from opsdesk.core.tools import ToolContext, ToolResult, ToolSpec
from opsdesk.core.types import ActorRef, SourceRef

ROLES: frozenset[Role] = STAFF_ROLES | {"agency_user", "system"}


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ScheduleFollowUp(_Input):
    ticket_id: str
    due_at: UtcDatetime
    check: Literal["refund_status", "waiver_answer", "reconfirmation", "custom"]


class NewHandoffBrief(_Input):
    ticket_id: str
    session_id: str | None = None
    intent: str
    bookings: list[str] = Field(default_factory=list)
    evidence: list[SourceRef] = Field(default_factory=list)
    sources_checked: list[SourceRef] = Field(default_factory=list)
    policies: list[str] = Field(default_factory=list)
    calculations: list[Calculation] = Field(default_factory=list)
    actions_taken: list[str] = Field(default_factory=list)
    current_state: str
    unresolved: list[str] = Field(default_factory=list)
    recommended_next_steps: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)


def _refused[T](ctx: ToolContext, error: ProblemError) -> ToolResult[T]:
    return ToolResult(ok=False, error=error.to_problem(), as_of=ctx.now, summary=error.detail[:200])


async def schedule_follow_up(ctx: ToolContext, data: ScheduleFollowUp) -> ToolResult[FollowUp]:
    from opsdesk.agent.followups import FOLLOW_UP_JOB_KIND
    from opsdesk.platform import public as platform

    if ctx.principal.role not in ROLES:
        return _refused(ctx, ProblemError("forbidden"))
    if data.due_at <= ctx.now:
        return _refused(ctx, ProblemError("validation_failed", detail="A follow-up must be due in the future."))
    key = (ctx.principal.user_id or "system", ctx.idempotency_key)
    scoped_idem_key = f"{ctx.principal.user_id or 'system'}:{ctx.idempotency_key}"
    candidate = FollowUp(
        id=new_id("fup"),
        ticket_id=data.ticket_id,
        due_at=data.due_at,
        check=data.check,
        state="scheduled",
        created_by=ActorRef.from_principal(ctx.principal).model_dump(),
    )
    follow_up = await persistence.upsert_follow_up(
        ctx.principal,
        candidate,
        idempotency_key=scoped_idem_key,
    )
    store().follow_ups[key] = follow_up
    await platform.enqueue_job(
        kind=FOLLOW_UP_JOB_KIND,
        payload={
            "follow_up_id": follow_up.id,
            "ticket_id": follow_up.ticket_id,
            "check": follow_up.check,
            "agency_id": ctx.principal.agency_id,
            "session_id": ctx.session_id,
            "requested_by_user_id": ctx.principal.user_id,
            "requested_by_role": ctx.principal.role,
            "requested_by_name": ctx.principal.display_name,
        },
        run_at=follow_up.due_at,
        idempotency_key=f"follow_up:{follow_up.id}",
    )
    return ToolResult(
        ok=True,
        data=follow_up,
        as_of=ctx.now,
        summary=f"Follow-up ({follow_up.check}) scheduled for {follow_up.ticket_id}",
    )


async def create_handoff_brief(ctx: ToolContext, data: NewHandoffBrief) -> ToolResult[HandoffBrief]:
    if ctx.principal.role not in ROLES:
        return _refused(ctx, ProblemError("forbidden"))
    key = (ctx.principal.user_id or "system", ctx.idempotency_key)
    brief = store().tool_briefs.get(key)
    if brief is None:
        brief = HandoffBrief(id=new_id("hof"), created_at=ctx.now, **data.model_dump())
        store().tool_briefs[key] = brief
        await persistence.upsert_handoff_brief(ctx.principal, brief)
    return ToolResult(ok=True, data=brief, as_of=ctx.now, summary=f"Hand-off brief {brief.id} for {data.ticket_id}")


TOOLS: list[ToolSpec] = [
    ToolSpec(
        name="agent.schedule_follow_up",
        description="Schedule a re-check on a ticket (refund status, waiver answer, reconfirmation) at a future time. "
        "Returns the FollowUp. Never contacts anyone by itself.",
        input_model=ScheduleFollowUp,
        output_model=FollowUp,
        side_effect="write",
        allowed_roles=ROLES,
        idempotent=True,
        model_visible=False,
        source_kind="opsdesk_ledger",
        owner="M1",
        handler=schedule_follow_up,
    ),
    ToolSpec(
        name="agent.create_handoff_brief",
        description="Record a hand-off brief for a ticket so a human can take over: evidence, sources, policies, "
        "calculations, actions taken, what is unresolved and next steps. Then escalate or route the ticket.",
        input_model=NewHandoffBrief,
        output_model=HandoffBrief,
        side_effect="write",
        allowed_roles=ROLES,
        idempotent=True,
        model_visible=False,
        source_kind="case_history",
        owner="M1",
        handler=create_handoff_brief,
    ),
]
