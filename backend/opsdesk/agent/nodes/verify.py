"""Verify stage: confirm the operation reached `verified` before saying completed."""

from __future__ import annotations

from opsdesk.agent import conversation, persistence, registry
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.conversation import ReplyPart
from opsdesk.agent.events import (
    OperationUpdatedEvent,
    StageChangedData,
    StageChangedEvent,
    StepCompletedEvent,
)
from opsdesk.agent.nodes import NodeHooks, deterministic_id
from opsdesk.agent.schemas import LedgerOperation
from opsdesk.agent.standins import tools_for_runtime


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    principal = state.principal.to_principal()
    state.stage = "verify"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="verify")))

    issue = state.actionable_issue()
    op = state.operations[-1] if state.operations else None
    if issue is None or op is None:
        state.route = "handoff"
        state.handoff_reason = "No executed operation available to verify."
        return state

    tools = tools_for_runtime()
    call = await registry.execute(
        "transactions.verify_operation",
        {"operation_id": op.id},
        principal=principal,
        stage="verify",
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "verify_op", op.id),
        session_id=state.session_id,
        tools=tools,
    )
    state.steps.append(call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=call.step))

    if not call.result.ok or not isinstance(call.result.data, LedgerOperation):
        state.route = "handoff"
        detail = call.result.error.detail if call.result.error else "Verification call failed."
        state.handoff_reason = detail
        return state

    verified_op = call.result.data
    state.operations = [existing for existing in state.operations if existing.id != verified_op.id] + [verified_op]
    hooks.emit(state.session_id, OperationUpdatedEvent(data=verified_op))

    if verified_op.state != "verified":
        state.route = "handoff"
        state.handoff_reason = (
            f"Operation {verified_op.id} did not reach verified state (current state: {verified_op.state}). "
            "Handing off for manual verification."
        )
        return state

    parts = [ReplyPart(kind="cancelled_verified", issue_id=issue.id, data={"booking_ref": verified_op.booking_ref})]
    composed, template_only = await conversation.compose_with_prose(
        state,
        hooks,
        parts,
        stage="verify",
        key="verified",
    )
    sent = await conversation.say(
        state,
        hooks,
        composed,
        key="verified",
        template_fallback=template_only,
        stage="verify",
    )
    if sent is None:
        return state

    from datetime import timedelta

    from opsdesk.agent import followups, tickets
    from opsdesk.agent.nodes import format_inr
    from opsdesk.core.time import now

    # Record verified completion on the issue's ticket using stage="execute" (keeping verify strictly read-only).
    tid = await tickets.ensure_ticket(state, hooks, issue=issue, stage="execute")
    charge_text = format_inr(verified_op.quote.breakdown.charge)
    refund_text = format_inr(verified_op.quote.breakdown.refund)
    waiver_part = (
        f"; waiver applied: {verified_op.quote.breakdown.waiver_applied}"
        if verified_op.quote.breakdown.waiver_applied
        else ""
    )
    ext_part = f"; supplier ref: {verified_op.external_ref}" if verified_op.external_ref else ""
    await tickets.add_note(
        state,
        hooks,
        ticket_id=tid,
        body=(
            f"Operation {verified_op.id} ({verified_op.type}) on {verified_op.booking_ref} verified: "
            f"charge {charge_text}, refund {refund_text}{waiver_part}{ext_part}."
        ),
        stage="execute",
        key=f"verified_{verified_op.id}",
    )
    await tickets.update_status(
        state,
        hooks,
        ticket_id=tid,
        status="resolved",
        stage="execute",
        key=f"verified_{verified_op.id}",
        reason=f"Verified {verified_op.type} ({verified_op.external_ref or verified_op.id})",
    )
    if tid and (verified_op.refund_ref or verified_op.quote.breakdown.refund.amount_minor > 0):
        sla_days = followups.policy_int(state.policy_rules, "refund.sla.days", 7)
        await followups.schedule_for_issue(
            state,
            hooks,
            ticket_id=tid,
            due_at=now() + timedelta(days=sla_days),
            check="refund_status",
            stage="execute",
            key=f"refund_{verified_op.id}",
        )

    issue.status = "resolved"
    await persistence.upsert_issue(principal, issue)

    state.stage = "done"
    state.route = "done"
    state.final_status = "completed"
    return state
