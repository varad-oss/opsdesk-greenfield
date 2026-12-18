"""Handoff stage: honest fallback for out-of-scope, not-found, failed, or secondary issues."""

from __future__ import annotations

from opsdesk.agent import persistence, registry
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.events import (
    AssistantMessageEvent,
    HandoffCreatedEvent,
    StageChangedData,
    StageChangedEvent,
    StepCompletedEvent,
)
from opsdesk.agent.nodes import NodeHooks, deterministic_id
from opsdesk.agent.schemas import AgentMessage, CaseIssue, HandoffBrief, Stage
from opsdesk.agent.standins import tools_for_runtime
from opsdesk.core.time import now


def _default_issue_handoff_reason(issue: CaseIssue) -> str:
    label = issue.intent_code.replace("_", " ")
    return f"Request ({label}) requires follow-up by an operations specialist."


async def create_brief_for_issue(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    issue: CaseIssue | None,
    reason: str,
    stage: Stage,
) -> HandoffBrief | None:
    """Create and persist one HandoffBrief via `agent.create_handoff_brief` (idempotent per issue)."""
    principal = state.principal.to_principal()
    ordinal_key = str(issue.ordinal) if issue is not None else "0"
    ticket_id = issue.ticket_id if issue is not None else None
    if ticket_id is None:
        ticket_id = await _open_ticket(state, hooks, issue=issue, reason=reason, stage=stage, ordinal_key=ordinal_key)
    if ticket_id is None:
        # No ticket means nobody would see the brief; leave the issue open rather than claim a hand-off.
        return None

    if issue is not None and issue.status == "handed_off" and any(h.ticket_id == ticket_id for h in state.handoffs):
        return next(h for h in state.handoffs if h.ticket_id == ticket_id)

    # Only include bookings that were actually verified visible to the principal.
    visible_bookings: list[str] = []
    if issue is not None:
        resolved_ref = state.booking_ref_by_issue.get(issue.id)
        if resolved_ref and resolved_ref in state.bookings:
            visible_bookings = [resolved_ref]
    else:
        visible_bookings = sorted(state.bookings.keys())

    evidence = [f.source for f in state.findings if issue is None or f.issue_id == issue.id]
    sources_checked = [src for step in state.steps for src in step.sources]

    call = await registry.execute(
        "agent.create_handoff_brief",
        {
            "ticket_id": ticket_id,
            "session_id": state.session_id,
            "intent": issue.intent_code if issue else "other",
            "bookings": visible_bookings,
            "evidence": [s.model_dump(mode="json") for s in evidence],
            "sources_checked": [s.model_dump(mode="json") for s in sources_checked],
            "policies": [],
            "calculations": [],
            "actions_taken": [s.summary for s in state.steps[-5:]],
            "current_state": reason,
            "unresolved": [reason],
            "recommended_next_steps": ["Review agency request and follow up directly with the agency."],
            "confidence": 0.9,
        },
        principal=principal,
        stage=stage,
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "handoff", ticket_id),
        session_id=state.session_id,
        ticket_id=ticket_id,
        tools=tools_for_runtime(),
    )
    state.steps.append(call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=call.step))

    brief: HandoffBrief | None = None
    if call.result.ok and isinstance(call.result.data, HandoffBrief):
        brief = call.result.data
        state.handoffs = [h for h in state.handoffs if h.id != brief.id] + [brief]
        await persistence.upsert_handoff_brief(principal, brief)
        await persistence.update_session_status(principal, state.session_id, "active", ticket_ids=[ticket_id])
        hooks.emit(state.session_id, HandoffCreatedEvent(data=brief))

    if issue is not None:
        issue.ticket_id = ticket_id
        issue.status = "handed_off"
        await persistence.upsert_issue(principal, issue)

    return brief


async def _open_ticket(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    issue: CaseIssue | None,
    reason: str,
    stage: Stage,
    ordinal_key: str,
) -> str | None:
    """Open the real ticket the brief belongs to, so the hand-off is visible in triage."""
    principal = state.principal.to_principal()
    ref = state.booking_ref_by_issue.get(issue.id) if issue is not None else None
    arguments: dict[str, object] = {
        "title": (issue.summary if issue is not None else "Agency request")[:200],
        "description": reason,
        "case_group_id": state.session_id,
    }
    if issue is not None and issue.intent_code != "other":
        arguments["intent_code"] = issue.intent_code
    if ref is not None:
        arguments["booking_ref"] = ref
    call = await registry.execute(
        "cases.create_ticket",
        arguments,
        principal=principal,
        stage=stage,
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "ticket", ordinal_key),
        session_id=state.session_id,
        tools=tools_for_runtime(),
    )
    state.steps.append(call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=call.step))
    ticket_id = getattr(call.result.data, "id", None) if call.result.ok else None
    return ticket_id if isinstance(ticket_id, str) else None


async def handoff_secondary_issues(state: CaseFile, hooks: NodeHooks, *, stage: Stage = "converse") -> list[CaseIssue]:
    """Create HandoffBriefs for every issue other than `state.actionable_issue_id`."""
    handed: list[CaseIssue] = []
    for issue in state.issues:
        if issue.id == state.actionable_issue_id:
            continue
        reason = state.handoff_reasons_by_issue.get(issue.id) or _default_issue_handoff_reason(issue)
        await create_brief_for_issue(state, hooks, issue=issue, reason=reason, stage=stage)
        handed.append(issue)
    return handed


def format_issue_handoff_line(state: CaseFile, issue: CaseIssue) -> str:
    ref = state.booking_ref_by_issue.get(issue.id)
    booking = state.bookings.get(ref) if ref else None
    if ref and booking:
        header = f"Booking {ref} ({booking.hotel}, {booking.city})"
    elif ref:
        header = f"Booking {ref}"
    else:
        header = issue.summary
    reason = state.handoff_reasons_by_issue.get(issue.id)
    if reason:
        return f"{issue.ordinal}. {header}: {reason} Passed to a colleague on our operations desk to follow up."
    label = issue.intent_code.replace("_", " ")
    return f"{issue.ordinal}. {header} ({label}): Passed to a colleague on our operations desk to follow up."


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    principal = state.principal.to_principal()
    state.stage = "handoff"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="handoff")))

    default_reason = state.handoff_reason or "This request requires an operations specialist."

    if not state.issues:
        await create_brief_for_issue(state, hooks, issue=None, reason=default_reason, stage="handoff")
        content = f"{default_reason} I have passed the details to a colleague on our operations desk to follow up."
    else:
        lines: list[str] = []
        for issue in state.issues:
            reason = state.handoff_reasons_by_issue.get(issue.id) or (
                default_reason if len(state.issues) == 1 else _default_issue_handoff_reason(issue)
            )
            await create_brief_for_issue(state, hooks, issue=issue, reason=reason, stage="handoff")
            if len(state.issues) == 1:
                content_single = (
                    f"{reason} I have passed the details to a colleague on our operations desk to follow up."
                )
                lines.append(content_single)
            else:
                lines.append(format_issue_handoff_line(state, issue))
        content = "\n".join(lines)

    reply = AgentMessage(
        id=deterministic_id("amsg", state.run_id, "handoff"),
        session_id=state.session_id,
        role="assistant",
        content=content,
        created_at=now(),
        run_id=state.run_id,
    )
    state.messages.append(reply)
    await persistence.add_message(principal, reply)
    hooks.emit(state.session_id, AssistantMessageEvent(data=reply))

    state.route = "done"
    state.final_status = "handed_off"
    return state
