"""Execute stage: validate quote freshness, record consent, and execute approved cancellation once."""

from __future__ import annotations

from opsdesk.agent import conversation, persistence, registry, tickets
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.conversation import ReplyPart
from opsdesk.agent.events import (
    OperationUpdatedEvent,
    RunWaitingData,
    RunWaitingEvent,
    StageChangedData,
    StageChangedEvent,
    StepCompletedEvent,
)
from opsdesk.agent.nodes import NodeHooks, deterministic_id
from opsdesk.agent.schemas import LedgerOperation
from opsdesk.agent.standins import (
    CancellationPolicyOutput,
    WaiverRequestSnapshot,
    standin_store,
    tools_for_runtime,
)
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef

MAX_REQUOTES = 5


def _trigger_requote(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    op: LedgerOperation,
    consent_request_id: str,
    reason: str,
    close_state: str,
) -> CaseFile:
    principal = state.principal.to_principal()
    actor = ActorRef.from_principal(principal.as_ai_agent()).model_dump()
    # shortcut: no contract tool closes a superseded operation, so only stand-in operations are closed;
    # drop this once M3's ledger expires the old operation itself on requote.
    closed = standin_store().mark_operation_closed(
        op.id,
        state="expired" if close_state == "expired" else "withdrawn",
        actor=actor,
        at=now(),
        note=f"Requote triggered ({reason})",
    )
    if closed is not None:
        state.operations = [existing for existing in state.operations if existing.id != closed.id] + [closed]
        hooks.emit(state.session_id, OperationUpdatedEvent(data=closed))

    if state.requote_round >= MAX_REQUOTES:
        state.route = "handoff"
        state.handoff_reason = "Quote kept changing before consent could be executed; handing off to operations."
        return state
    state.prior_quote = op.quote
    state.prior_consent_request_id = consent_request_id
    state.requote_reason = reason
    state.requote_round += 1
    state.consent_prompted = False
    state.consent_decision = None
    state.route = "requote"
    return state


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    principal = state.principal.to_principal()
    state.stage = "execute"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="execute")))

    issue = state.actionable_issue()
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
    expired_flag = bool(decision_data.get("expired"))
    conditions: list[dict[str, object]] = [
        dict(c) for c in (decision_data.get("conditions") or []) if isinstance(c, dict)
    ]
    tools = tools_for_runtime()

    # Safety guard: never execute on a superseded or declined consent request.
    matching_cr = next((c for c in state.consent_requests if c.id == consent_request_id), None)
    if decision == "approved" and matching_cr is not None and matching_cr.state in ("superseded", "declined"):
        state.route = "handoff"
        state.handoff_reason = f"Cannot execute on a {matching_cr.state} consent request."
        return state

    # Declined on an already-expired quote -> withdraw without requoting or executing.
    if decision != "approved" and (expired_flag or op.quote.valid_until < now()):
        actor = ActorRef.from_principal(principal.as_ai_agent()).model_dump()
        closed = standin_store().mark_operation_closed(
            op.id, state="withdrawn", actor=actor, at=now(), note="Declined after quote expiry"
        )
        if closed is not None:
            state.operations = [existing for existing in state.operations if existing.id != closed.id] + [closed]
            hooks.emit(state.session_id, OperationUpdatedEvent(data=closed))
        declined_text = conversation.compose(
            state,
            [ReplyPart(kind="declined", issue_id=issue.id, data={"booking_ref": op.booking_ref})],
        )
        sent = await conversation.say(
            state,
            hooks,
            declined_text,
            key="declined",
            template_fallback=declined_text,
            stage="execute",
        )
        if sent is None:
            return state
        await tickets.add_note(
            state,
            hooks,
            ticket_id=issue.ticket_id,
            body=(
                f"Agency declined {op.type.replace('_', ' ')} for {op.booking_ref} "
                "after quote expiry; operation withdrawn."
            ),
            stage="execute",
            key="declined_expired",
        )
        await tickets.update_status(
            state,
            hooks,
            ticket_id=issue.ticket_id,
            status="resolved",
            stage="execute",
            key="declined_expired",
            reason="Agency declined after quote expiry",
        )
        issue.status = "resolved"
        await persistence.upsert_issue(principal, issue)
        state.route = "done"
        state.final_status = "completed"
        return state

    # On approval, verify the quote is still fresh and (for cancellations) the policy tier has not changed.
    if decision == "approved":
        quote_expired = expired_flag or (op.quote.valid_until < now())
        tier_changed = False
        if op.type in ("cancel_booking", "cancel_item"):
            recheck_call = await registry.execute(
                "travel.get_cancellation_policy",
                {"booking_ref": op.booking_ref},
                principal=principal,
                stage="execute",
                run_id=state.run_id,
                step_id=deterministic_id("stp", state.run_id, "execute_recheck", op.id),
                session_id=state.session_id,
                tools=tools,
            )
            state.steps.append(recheck_call.step)
            state.step_counter += 1
            await persistence.upsert_step(principal, recheck_call.step)
            hooks.emit(state.session_id, StepCompletedEvent(data=recheck_call.step))

            if recheck_call.result.ok and isinstance(recheck_call.result.data, CancellationPolicyOutput):
                fresh_policy = recheck_call.result.data
                state.policies[op.booking_ref] = fresh_policy
                if not op.quote.breakdown.waiver_applied and (
                    fresh_policy.current_tier.charge.amount_minor != op.quote.breakdown.charge.amount_minor
                    or fresh_policy.current_tier.label != op.quote.policy_tier_label
                ):
                    tier_changed = True

        if quote_expired or tier_changed:
            if matching_cr is not None and matching_cr.state == "pending":
                expired_cr = matching_cr.model_copy(update={"state": "expired"})
                await persistence.upsert_consent_request(principal, expired_cr)
                state.consent_requests = [expired_cr if c.id == expired_cr.id else c for c in state.consent_requests]
            reason = "tier_crossed" if tier_changed else "quote_expired"
            return _trigger_requote(
                state,
                hooks,
                op=op,
                consent_request_id=consent_request_id,
                reason=reason,
                close_state="expired" if quote_expired else "withdrawn",
            )

    # 1. Record consent against the ledger operation (idempotent; skip if already approved via escalation).
    if op.state != "approved":
        consent_args: dict[str, object] = {
            "operation_id": op.id,
            "consent_request_id": consent_request_id,
            "quote_hash": quote_hash,
            "decision": "approved" if decision == "approved" else "declined",
        }
        if conditions:
            consent_args["conditions"] = conditions
        consent_call = await registry.execute(
            "transactions.record_consent",
            consent_args,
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
            err_code = consent_call.result.error.code if consent_call.result.error else ""
            if decision == "approved" and err_code in ("quote_expired", "consent_mismatch"):
                return _trigger_requote(
                    state,
                    hooks,
                    op=op,
                    consent_request_id=consent_request_id,
                    reason="quote_expired" if err_code == "quote_expired" else "tier_crossed",
                    close_state="expired",
                )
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
        declined_text = conversation.compose(
            state,
            [ReplyPart(kind="declined", issue_id=issue.id, data={"booking_ref": op.booking_ref})],
        )
        sent = await conversation.say(
            state,
            hooks,
            declined_text,
            key="declined",
            template_fallback=declined_text,
            stage="execute",
        )
        if sent is None:
            return state
        await tickets.add_note(
            state,
            hooks,
            ticket_id=issue.ticket_id,
            body=(
                f"Agency declined {op.type.replace('_', ' ')} for {op.booking_ref}; "
                "operation withdrawn with no changes made."
            ),
            stage="execute",
            key="declined",
        )
        await tickets.update_status(
            state,
            hooks,
            ticket_id=issue.ticket_id,
            status="resolved",
            stage="execute",
            key="declined",
            reason="Agency declined operation",
        )
        issue.status = "resolved"
        await persistence.upsert_issue(principal, issue)
        state.route = "done"
        state.final_status = "completed"
        return state

    # 1b. Conditional consent with `waiver_approved`: request supplier waiver before executing.
    waiver_cond = next((c for c in conditions if c.get("type") == "waiver_approved"), None)
    if waiver_cond is not None and not op.quote.breakdown.waiver_applied:
        state.conditional_consent_conditions = conditions
        raw_val = str(waiver_cond.get("value") or "").strip()
        if raw_val.startswith("waiver."):
            reason_code = raw_val.removeprefix("waiver.").replace(".", "_")
        elif raw_val and raw_val != "required":
            reason_code = raw_val.replace(".", "_")
        else:
            reason_code = "force_majeure_airspace"
        evidence_doc_ids = list(dict.fromkeys(doc_id for m in state.messages for doc_id in m.attachment_document_ids))
        waiver_call = await registry.execute(
            "supply.request_waiver",
            {
                "booking_ref": op.booking_ref,
                "item_ids": list(op.quote.item_ids),
                "reason_code": reason_code,
                "evidence_document_ids": evidence_doc_ids,
                "ticket_id": issue.ticket_id,
            },
            principal=principal,
            stage="execute",
            run_id=state.run_id,
            step_id=deterministic_id("stp", state.run_id, "request_waiver", op.id),
            session_id=state.session_id,
            tools=tools,
        )
        state.steps.append(waiver_call.step)
        state.step_counter += 1
        await persistence.upsert_step(principal, waiver_call.step)
        hooks.emit(state.session_id, StepCompletedEvent(data=waiver_call.step))

        if not waiver_call.result.ok or not isinstance(waiver_call.result.data, WaiverRequestSnapshot):
            state.route = "handoff"
            detail = waiver_call.result.error.detail if waiver_call.result.error else "Waiver request failed."
            state.handoff_reason = detail
            return state

        waiver = waiver_call.result.data
        state.pending_waiver_id = waiver.id
        state.pending_waiver_ref = waiver.waiver_ref
        state.waiver_conditions_text = waiver.conditions

        # Contract §13: register wait, then re-read source once so an early answer is never missed.
        await persistence.register_wait(principal, state.run_id, "supplier", waiver.id)
        recheck_waiver = await registry.execute(
            "supply.get_waiver",
            {"waiver_id": waiver.id},
            principal=principal,
            stage="execute",
            run_id=state.run_id,
            step_id=deterministic_id("stp", state.run_id, "get_waiver", waiver.id),
            session_id=state.session_id,
            tools=tools,
        )
        state.steps.append(recheck_waiver.step)
        state.step_counter += 1
        await persistence.upsert_step(principal, recheck_waiver.step)
        hooks.emit(state.session_id, StepCompletedEvent(data=recheck_waiver.step))
        if recheck_waiver.result.ok and isinstance(recheck_waiver.result.data, WaiverRequestSnapshot):
            waiver = recheck_waiver.result.data
            state.pending_waiver_ref = waiver.waiver_ref
            state.waiver_conditions_text = waiver.conditions

        if waiver.state == "approved":
            await persistence.resolve_wait(principal, waiver.id)
            state.waiver_outcome = "approved"
            state.waiver_auto_execute = True
            return _trigger_requote(
                state,
                hooks,
                op=op,
                consent_request_id=consent_request_id,
                reason="waiver_approved",
                close_state="withdrawn",
            )
        if waiver.state == "declined":
            await persistence.resolve_wait(principal, waiver.id)
            state.waiver_outcome = "declined"
            state.waiver_auto_execute = False
            return _trigger_requote(
                state,
                hooks,
                op=op,
                consent_request_id=consent_request_id,
                reason="waiver_declined",
                close_state="withdrawn",
            )

        # Still waiting for supplier decision -> notify user and pause in await_external.
        wait_text = conversation.compose(
            state,
            [
                ReplyPart(
                    kind="waiver_requested",
                    issue_id=issue.id,
                    data={"booking_ref": op.booking_ref, "waiver_ref": waiver.waiver_ref},
                )
            ],
        )
        sent = await conversation.say(
            state,
            hooks,
            wait_text,
            key=("waiver_requested", waiver.id),
            template_fallback=wait_text,
            stage="execute",
        )
        if sent is None:
            return state
        await tickets.add_note(
            state,
            hooks,
            ticket_id=issue.ticket_id,
            body=(
                f"Requested supplier waiver {waiver.waiver_ref} for {op.booking_ref}; waiting for supplier decision."
            ),
            stage="execute",
            key=f"waiver_req_{waiver.id}",
        )
        await tickets.update_status(
            state,
            hooks,
            ticket_id=issue.ticket_id,
            status="pending",
            stage="execute",
            key=f"waiver_req_{waiver.id}",
            reason=f"Waiting for supplier waiver {waiver.waiver_ref}",
        )
        if issue.ticket_id:
            from datetime import timedelta

            from opsdesk.agent import followups

            silence_hours = followups.policy_int(state.policy_rules, "supplier.silence.escalation_hours", 48)
            await followups.schedule_for_issue(
                state,
                hooks,
                ticket_id=issue.ticket_id,
                due_at=now() + timedelta(hours=silence_hours),
                check="waiver_answer",
                stage="execute",
                key=f"waiver_{waiver.id}",
            )
        issue.status = "awaiting_external"
        await persistence.upsert_issue(principal, issue)
        await persistence.update_session_status(principal, state.session_id, "waiting_external")
        state.waiting_external_kind = "supplier"
        state.waiting_external_key = waiver.id
        state.final_status = "waiting_external"
        hooks.emit(
            state.session_id,
            RunWaitingEvent(
                data=RunWaitingData(
                    run_id=state.run_id,
                    waiting_for="supplier",
                    detail=f"Waiting for supplier waiver decision ({waiver.waiver_ref})",
                )
            ),
        )
        state.route = "wait_external"
        return state

    # 1c. Conditional consent with `max_charge`: refuse execution if quoted charge exceeds the cap.
    for cond in conditions:
        if cond.get("type") == "max_charge":
            cval = cond.get("value")
            if isinstance(cval, dict) and isinstance(cval.get("amount_minor"), int):
                if op.quote.breakdown.charge.amount_minor > cval["amount_minor"]:
                    return _trigger_requote(
                        state,
                        hooks,
                        op=op,
                        consent_request_id=consent_request_id,
                        reason="max_charge_exceeded",
                        close_state="withdrawn",
                    )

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
        err_code = exec_call.result.error.code if exec_call.result.error else ""
        if err_code == "approval_required":
            approval_key = op.approval_id or op.id
            await persistence.register_wait(principal, state.run_id, "approval", approval_key)
            # Contract §13: re-read source once after registering wait.
            recheck_op = await registry.execute(
                "transactions.get_operation",
                {"operation_id": op.id},
                principal=principal,
                stage="execute",
                run_id=state.run_id,
                step_id=deterministic_id("stp", state.run_id, "get_op_approval", op.id),
                session_id=state.session_id,
                tools=tools,
            )
            state.steps.append(recheck_op.step)
            state.step_counter += 1
            await persistence.upsert_step(principal, recheck_op.step)
            hooks.emit(state.session_id, StepCompletedEvent(data=recheck_op.step))
            if recheck_op.result.ok and isinstance(recheck_op.result.data, LedgerOperation):
                op = recheck_op.result.data
                state.operations = [existing for existing in state.operations if existing.id != op.id] + [op]
                approval_key = op.approval_id or approval_key

            if op.state == "approved":
                await persistence.resolve_wait(principal, approval_key)
                retry_call = await registry.execute(
                    "transactions.execute_operation",
                    {"operation_id": op.id, "quote_hash": quote_hash},
                    principal=principal,
                    stage="execute",
                    run_id=state.run_id,
                    step_id=deterministic_id("stp", state.run_id, "execute_op_post_approval", op.id),
                    session_id=state.session_id,
                    tools=tools,
                )
                state.steps.append(retry_call.step)
                state.step_counter += 1
                await persistence.upsert_step(principal, retry_call.step)
                hooks.emit(state.session_id, StepCompletedEvent(data=retry_call.step))
                if retry_call.result.ok and isinstance(retry_call.result.data, LedgerOperation):
                    op = retry_call.result.data
                    state.operations = [existing for existing in state.operations if existing.id != op.id] + [op]
                    hooks.emit(state.session_id, OperationUpdatedEvent(data=op))
                    state.route = "continue"
                    return state
            elif op.state == "withdrawn":
                await persistence.resolve_wait(principal, approval_key)
                rej_text = conversation.compose(
                    state,
                    [ReplyPart(kind="approval_rejected", issue_id=issue.id, data={"booking_ref": op.booking_ref})],
                )
                sent = await conversation.say(
                    state,
                    hooks,
                    rej_text,
                    key=("approval_rejected", approval_key),
                    template_fallback=rej_text,
                    stage="execute",
                )
                if sent is None:
                    return state
                await tickets.add_note(
                    state,
                    hooks,
                    ticket_id=issue.ticket_id,
                    body=f"Internal approval {approval_key} rejected for {op.booking_ref}; operation withdrawn.",
                    stage="execute",
                    key=f"approval_rej_{approval_key}",
                )
                await tickets.update_status(
                    state,
                    hooks,
                    ticket_id=issue.ticket_id,
                    status="resolved",
                    stage="execute",
                    key=f"approval_rej_{approval_key}",
                    reason=f"Internal approval {approval_key} rejected",
                )
                issue.status = "resolved"
                await persistence.upsert_issue(principal, issue)
                state.route = "done"
                state.final_status = "completed"
                return state
            else:
                wait_text = conversation.compose(
                    state,
                    [ReplyPart(kind="approval_waiting", issue_id=issue.id, data={"booking_ref": op.booking_ref})],
                )
                sent = await conversation.say(
                    state,
                    hooks,
                    wait_text,
                    key=("approval_waiting", approval_key),
                    template_fallback=wait_text,
                    stage="execute",
                )
                if sent is None:
                    return state
                await tickets.add_note(
                    state,
                    hooks,
                    ticket_id=issue.ticket_id,
                    body=f"Waiting for internal approval ({approval_key}) for {op.booking_ref}.",
                    stage="execute",
                    key=f"approval_wait_{approval_key}",
                )
                await tickets.update_status(
                    state,
                    hooks,
                    ticket_id=issue.ticket_id,
                    status="pending",
                    stage="execute",
                    key=f"approval_wait_{approval_key}",
                    reason=f"Waiting for internal approval {approval_key}",
                )
                issue.status = "awaiting_external"
                await persistence.upsert_issue(principal, issue)
                await persistence.update_session_status(principal, state.session_id, "waiting_external")
                state.pending_approval_id = approval_key
                state.waiting_external_kind = "approval"
                state.waiting_external_key = approval_key
                state.final_status = "waiting_external"
                hooks.emit(
                    state.session_id,
                    RunWaitingEvent(
                        data=RunWaitingData(
                            run_id=state.run_id,
                            waiting_for="approval",
                            detail=f"Waiting for internal approval ({approval_key})",
                        )
                    ),
                )
                state.route = "wait_external"
                return state

        if err_code in ("quote_expired", "consent_mismatch"):
            return _trigger_requote(
                state,
                hooks,
                op=op,
                consent_request_id=consent_request_id,
                reason="quote_expired" if err_code == "quote_expired" else "tier_crossed",
                close_state="expired",
            )
        state.route = "handoff"
        detail = exec_call.result.error.detail if exec_call.result.error else "Operation execution failed."
        state.handoff_reason = detail
        return state

    op = exec_call.result.data
    state.operations = [existing for existing in state.operations if existing.id != op.id] + [op]
    hooks.emit(state.session_id, OperationUpdatedEvent(data=op))

    state.route = "continue"
    return state
