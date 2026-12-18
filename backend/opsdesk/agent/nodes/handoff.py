"""Handoff stage: honest fallback for out-of-scope, not-found, or unverified requests."""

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
from opsdesk.agent.schemas import AgentMessage, HandoffBrief
from opsdesk.agent.standins import tools_for_runtime
from opsdesk.core.time import now


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    principal = state.principal.to_principal()
    state.stage = "handoff"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="handoff")))

    issue = state.issues[0] if state.issues else None
    reason = state.handoff_reason or "This request requires an operations specialist."
    ticket_id = (issue.ticket_id if issue and issue.ticket_id else None) or deterministic_id("tkt", state.run_id, "0")

    # Only include bookings that were actually verified visible to the principal.
    visible_bookings = sorted(state.bookings.keys())
    evidence = [f.source for f in state.findings]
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
        stage="handoff",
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

    reply = AgentMessage(
        id=deterministic_id("amsg", state.run_id, "handoff"),
        session_id=state.session_id,
        role="assistant",
        content=f"{reason} I have passed the details to a colleague on our operations desk to follow up.",
        created_at=now(),
        run_id=state.run_id,
    )
    state.messages.append(reply)
    await persistence.add_message(principal, reply)
    hooks.emit(state.session_id, AssistantMessageEvent(data=reply))

    state.route = "done"
    state.final_status = "handed_off"
    return state
