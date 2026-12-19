"""Handoff stage: compose verified briefs, create real tickets, and escalate or route them."""

from __future__ import annotations

from opsdesk.agent import conversation, handoff_composer, persistence, registry
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.conversation import ReplyPart
from opsdesk.agent.events import (
    HandoffCreatedEvent,
    StageChangedData,
    StageChangedEvent,
    StepCompletedEvent,
)
from opsdesk.agent.nodes import NodeHooks, deterministic_id
from opsdesk.agent.schemas import CaseIssue, HandoffBrief, Stage
from opsdesk.agent.standins import tools_for_runtime


def _default_issue_handoff_reason(issue: CaseIssue) -> str:
    label = issue.intent_code.replace("_", " ")
    return f"Request ({label}) requires follow-up by an operations specialist."


async def _escalate_or_route_ticket(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    issue: CaseIssue | None,
    ticket_id: str,
    brief_id: str,
    reason: str,
    trigger_kind: str | None,
    confidence: float,
    stage: Stage,
) -> None:
    """Escalate or route the ticket, falling back gracefully on permission error."""
    principal = state.principal.to_principal()
    tools = tools_for_runtime()
    escalate_first = handoff_composer.should_escalate(
        state,
        issue=issue,
        reason=reason,
        trigger_kind=trigger_kind,
        confidence=confidence,
    )
    hints = handoff_composer.routing_hints_for_issue(state, issue)

    async def _call_escalate(suffix: str = "") -> registry.ToolCall:
        return await registry.execute(
            "cases.escalate_ticket",
            {"ticket_id": ticket_id, "reason": reason[:500], "brief_id": brief_id},
            principal=principal,
            stage=stage,
            run_id=state.run_id,
            step_id=deterministic_id("stp", state.run_id, "escalate", ticket_id, suffix)
            if suffix
            else deterministic_id("stp", state.run_id, "escalate", ticket_id),
            session_id=state.session_id,
            ticket_id=ticket_id,
            tools=tools,
        )

    async def _call_route(suffix: str = "") -> registry.ToolCall:
        args: dict[str, object] = {"ticket_id": ticket_id}
        if hints:
            args["hints"] = hints
        return await registry.execute(
            "cases.route_ticket",
            args,
            principal=principal,
            stage=stage,
            run_id=state.run_id,
            step_id=deterministic_id("stp", state.run_id, "route", ticket_id, suffix)
            if suffix
            else deterministic_id("stp", state.run_id, "route", ticket_id),
            session_id=state.session_id,
            ticket_id=ticket_id,
            tools=tools,
        )

    primary = await (_call_escalate() if escalate_first else _call_route())
    state.steps.append(primary.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, primary.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=primary.step))

    if primary.result.ok:
        return

    err_code = primary.result.error.code if primary.result.error else "error"
    if err_code == "forbidden":
        primary_name = "cases.escalate_ticket" if escalate_first else "cases.route_ticket"
        fallback_name = "cases.route_ticket" if escalate_first else "cases.escalate_ticket"
        await handoff_composer.record_guardrail_step(
            state,
            hooks,
            step_id=deterministic_id("stp", state.run_id, "dispatch_fallback", ticket_id),
            stage=stage,
            kind="decision",
            name="handoff_dispatch_fallback",
            summary=f"{primary_name} refused (forbidden); falling back to {fallback_name}",
            status="ok",
        )
        fallback = await (_call_route("fb") if escalate_first else _call_escalate("fb"))
        state.steps.append(fallback.step)
        state.step_counter += 1
        await persistence.upsert_step(principal, fallback.step)
        hooks.emit(state.session_id, StepCompletedEvent(data=fallback.step))


async def create_brief_for_issue(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    issue: CaseIssue | None,
    reason: str,
    stage: Stage,
) -> HandoffBrief | None:
    """Create, verify, persist, and escalate/route one HandoffBrief (idempotent per issue)."""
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

    trigger_kind = (state.trigger_by_issue.get(issue.id) if issue is not None else None) or state.handoff_trigger

    draft = await handoff_composer.compose_brief_with_summary(
        state,
        hooks,
        issue=issue,
        reason=reason,
        stage=stage,
        trigger_kind=trigger_kind,
    )

    call = await registry.execute(
        "agent.create_handoff_brief",
        {
            "ticket_id": ticket_id,
            "session_id": state.session_id,
            "intent": draft.intent,
            "bookings": draft.bookings,
            "evidence": [s.model_dump(mode="json") for s in draft.evidence],
            "sources_checked": [s.model_dump(mode="json") for s in draft.sources_checked],
            "policies": draft.policies,
            "calculations": [c.model_dump(mode="json") for c in draft.calculations],
            "actions_taken": draft.actions_taken,
            "current_state": draft.current_state,
            "unresolved": draft.unresolved,
            "recommended_next_steps": draft.recommended_next_steps,
            "confidence": draft.confidence,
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

        await _escalate_or_route_ticket(
            state,
            hooks,
            issue=issue,
            ticket_id=ticket_id,
            brief_id=brief.id,
            reason=reason,
            trigger_kind=trigger_kind,
            confidence=draft.confidence,
            stage=stage,
        )

    if issue is not None:
        issue.ticket_id = ticket_id
        if brief is not None:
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


HONEST_HANDOFF = (
    "I could not confirm every detail of my answer, so I have passed this to the operations team. "
    "They will follow up in this conversation."
)


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    state.stage = "handoff"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="handoff")))

    default_reason = state.handoff_reason or "This request requires an operations specialist."
    parts: list[ReplyPart] = []

    if not state.issues:
        await create_brief_for_issue(state, hooks, issue=None, reason=default_reason, stage="handoff")
        parts.append(ReplyPart(kind="handoff", data={"reason": default_reason}))
    else:
        for issue in state.issues:
            if issue.status == "resolved":
                continue
            reason = state.handoff_reasons_by_issue.get(issue.id) or (
                default_reason
                if (len(state.issues) == 1 or state.handoff_trigger is not None)
                else _default_issue_handoff_reason(issue)
            )
            await create_brief_for_issue(state, hooks, issue=issue, reason=reason, stage="handoff")
            parts.append(ReplyPart(kind="handoff", issue_id=issue.id, ordinal=issue.ordinal, data={"reason": reason}))

    sent = None
    if not state.verification_failed and parts:
        content = conversation.compose(state, parts)
        sent = await conversation.say(
            state,
            hooks,
            content,
            key="handoff",
            template_fallback=content,
            stage="handoff",
        )
    if sent is None:
        # The checked reply could not be sent; never leave the user without an answer.
        await conversation.say(state, hooks, HONEST_HANDOFF, key="handoff_honest", stage="handoff")

    state.route = "done"
    state.final_status = "handed_off"
    return state
