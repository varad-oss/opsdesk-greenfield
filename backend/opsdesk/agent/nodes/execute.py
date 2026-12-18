"""Execute stage: record consent decision and execute approved cancellation once."""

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
from opsdesk.agent.nodes import NodeHooks, deterministic_id
from opsdesk.agent.schemas import AgentMessage, LedgerOperation
from opsdesk.agent.standins import tools_for_runtime
from opsdesk.core.time import now


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    principal = state.principal.to_principal()
    state.stage = "execute"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="execute")))

    issue = state.issues[0] if state.issues else None
    op = state.operations[-1] if state.operations else None
    decision_data = state.consent_decision or {}
    if issue is None or op is None:
        state.route = "handoff"
        state.handoff_reason = "No operation available to execute."
        return state

    decision = str(decision_data.get("decision", "declined"))
    consent_request_id = str(
        decision_data.get("consent_request_id")
        or (state.consent_requests[-1].id if state.consent_requests else deterministic_id("crq", state.run_id, op.id))
    )
    quote_hash = str(decision_data.get("quote_hash") or op.quote.quote_hash)
    tools = tools_for_runtime()

    # 1. Record consent against the ledger operation (idempotent).
    consent_call = await registry.execute(
        "transactions.record_consent",
        {
            "operation_id": op.id,
            "consent_request_id": consent_request_id,
            "quote_hash": quote_hash,
            "decision": "approved" if decision == "approved" else "declined",
        },
        principal=principal,
        stage="execute",
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "execute_consent", op.id),
        session_id=state.session_id,
        tools=tools,
    )
    state.steps.append(consent_call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, consent_call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=consent_call.step))

    if not consent_call.result.ok or not isinstance(consent_call.result.data, LedgerOperation):
        state.route = "handoff"
        detail = consent_call.result.error.detail if consent_call.result.error else "Consent recording failed."
        state.handoff_reason = detail
        return state

    op = consent_call.result.data
    state.operations = [existing for existing in state.operations if existing.id != op.id] + [op]
    hooks.emit(state.session_id, OperationUpdatedEvent(data=op))

    # Update ConsentRequest state in state and DB.
    target_cr_state = "approved" if decision == "approved" else "declined"
    updated_crs = []
    for cr in state.consent_requests:
        if cr.id == consent_request_id:
            cr = cr.model_copy(update={"state": target_cr_state})
            await persistence.upsert_consent_request(principal, cr)
        updated_crs.append(cr)
    state.consent_requests = updated_crs

    # Declined -> withdrawn, nothing executed, run completed.
    if decision != "approved":
        booking = state.bookings.get(op.booking_ref)
        hotel = f" ({booking.hotel})" if booking else ""
        reply = AgentMessage(
            id=deterministic_id("amsg", state.run_id, "declined"),
            session_id=state.session_id,
            role="assistant",
            content=(
                f"Understood — no changes were made to booking {op.booking_ref}{hotel}. "
                "The cancellation request has been withdrawn."
            ),
            created_at=now(),
            run_id=state.run_id,
        )
        state.messages.append(reply)
        await persistence.add_message(principal, reply)
        issue.status = "resolved"
        await persistence.upsert_issue(principal, issue)
        hooks.emit(state.session_id, AssistantMessageEvent(data=reply))
        state.route = "done"
        state.final_status = "completed"
        return state

    # 2. Approved -> execute through the ledger with a deterministic step_id.
    exec_call = await registry.execute(
        "transactions.execute_operation",
        {"operation_id": op.id, "quote_hash": quote_hash},
        principal=principal,
        stage="execute",
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "execute_op", op.id),
        session_id=state.session_id,
        tools=tools,
    )
    state.steps.append(exec_call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, exec_call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=exec_call.step))

    if not exec_call.result.ok or not isinstance(exec_call.result.data, LedgerOperation):
        state.route = "handoff"
        detail = exec_call.result.error.detail if exec_call.result.error else "Operation execution failed."
        state.handoff_reason = detail
        return state

    op = exec_call.result.data
    state.operations = [existing for existing in state.operations if existing.id != op.id] + [op]
    hooks.emit(state.session_id, OperationUpdatedEvent(data=op))

    state.route = "continue"
    return state
