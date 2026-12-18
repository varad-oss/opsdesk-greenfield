"""Verify stage: independent read-back verification before stating cancellation is completed."""

from __future__ import annotations

from opsdesk.agent import persistence, registry
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.events import (
    AssistantMessageEvent,
    OperationUpdatedEvent,
    StageChangedData,
    StageChangedEvent,
    StepCompletedEvent,
)
from opsdesk.agent.nodes import NodeHooks, deterministic_id, format_inr
from opsdesk.agent.schemas import AgentMessage, LedgerOperation
from opsdesk.agent.standins import tools_for_runtime
from opsdesk.core.time import now


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    principal = state.principal.to_principal()
    state.stage = "verify"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="verify")))

    issue = state.issues[0] if state.issues else None
    op = state.operations[-1] if state.operations else None
    if issue is None or op is None:
        state.route = "handoff"
        state.handoff_reason = "No executed operation available to verify."
        return state

    verify_call = await registry.execute(
        "transactions.verify_operation",
        {"operation_id": op.id},
        principal=principal,
        stage="verify",
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "verify", op.id),
        session_id=state.session_id,
        tools=tools_for_runtime(),
    )
    state.steps.append(verify_call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, verify_call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=verify_call.step))

    if not verify_call.result.ok or not isinstance(verify_call.result.data, LedgerOperation):
        state.route = "handoff"
        state.handoff_reason = f"Could not verify cancellation for {op.booking_ref}."
        return state

    op = verify_call.result.data
    state.operations = [existing for existing in state.operations if existing.id != op.id] + [op]
    hooks.emit(state.session_id, OperationUpdatedEvent(data=op))

    # Only at state == "verified" may we tell the user the booking is cancelled.
    if op.state != "verified":
        state.route = "handoff"
        state.handoff_reason = f"Operation {op.id} is in state {op.state}, not verified."
        return state

    booking = state.bookings.get(op.booking_ref)
    if booking is not None:
        state.bookings[op.booking_ref] = booking.model_copy(update={"status": "cancelled"})
    hotel = f" ({booking.hotel})" if booking else ""
    ref_note = f" (reference {op.external_ref})" if op.external_ref else ""
    charge_text = format_inr(op.quote.breakdown.charge)
    refund_text = format_inr(op.quote.breakdown.refund)

    reply = AgentMessage(
        id=deterministic_id("amsg", state.run_id, "verified"),
        session_id=state.session_id,
        role="assistant",
        content=(
            f"Booking {op.booking_ref}{hotel} is now cancelled and verified{ref_note}. "
            f"Cancellation charge: {charge_text}; refund: {refund_text}."
        ),
        created_at=now(),
        run_id=state.run_id,
    )
    state.messages.append(reply)
    await persistence.add_message(principal, reply)

    issue.status = "resolved"
    await persistence.upsert_issue(principal, issue)
    hooks.emit(state.session_id, AssistantMessageEvent(data=reply))

    state.stage = "done"
    state.route = "done"
    state.final_status = "completed"
    return state
