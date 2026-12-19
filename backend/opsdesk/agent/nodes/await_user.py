"""Wait nodes: the only nodes that interrupt.

LangGraph re-runs an interrupted node from its start on resume, so these nodes do nothing before
`interrupt`; the question or consent prompt is sent once by the node before them.
"""

from __future__ import annotations

from opsdesk.agent import adapters, persistence
from opsdesk.agent import consent as consent_mgr
from opsdesk.agent import public as agent_public
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.nodes import NodeHooks, resolve_context
from opsdesk.agent.schemas import AgentMessage
from opsdesk.agent.standins import standin_store
from opsdesk.core.time import now


async def clarify(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    candidates = state.candidates_by_issue.get(state.clarify_issue_id or "", [])
    payload = hooks.interrupt(
        {
            "kind": "clarify",
            "run_id": state.run_id,
            "issue_id": state.clarify_issue_id,
            "candidates": [b.ref for b in candidates],
        }
    )
    state.started_at = now()
    answer = str(payload.get("answer", "")) if isinstance(payload, dict) else str(payload)
    return await resolve_context.apply_answer(state, answer, hooks)


async def consent(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    pending = [c for c in state.consent_requests if c.state == "pending"]
    cr = pending[-1] if pending else state.consent_requests[-1]
    payload = hooks.interrupt(
        {
            "kind": "consent",
            "run_id": state.run_id,
            "consent_request_id": cr.id,
            "operation_id": cr.operation_id,
            "quote_hash": cr.quote_hash,
        }
    )
    state.started_at = now()
    principal = state.principal.to_principal()

    # A chat message arrived while waiting for consent: attempt deterministic NL parsing.
    if isinstance(payload, dict) and payload.get("kind") == "user_message":
        user_text = str(payload.get("text", ""))
        msg_id = payload.get("message_id")
        if isinstance(msg_id, str) and not any(m.id == msg_id for m in state.messages):
            state.messages.append(
                AgentMessage(
                    id=msg_id,
                    session_id=state.session_id,
                    role="user",
                    content=user_text,
                    created_at=now(),
                    run_id=state.run_id,
                )
            )
        last_assistant = next((m.content for m in reversed(state.messages) if m.role == "assistant"), None)
        nl_decision = consent_mgr.natural_language_decision(
            user_text,
            pending,
            last_assistant_message=last_assistant,
        )
        if nl_decision is None:
            state.consent_remind_count += 1
            state.route = "remind"
            return state

        target = pending[0]
        op = standin_store().operations.get(target.operation_id)
        if op is None:
            op = next((o for o in reversed(state.operations) if o.id == target.operation_id), None)
        outcome = consent_mgr.validate_decision(
            target,
            nl_decision,
            target.quote_hash,
            at=now(),
            quote_valid_until=op.quote.valid_until if op is not None else None,
        )
        await persistence.upsert_consent_request(principal, outcome.request)
        agent_public.record_consent_proof(
            target.id,
            channel="assistant_message",
            evidence_message_id=msg_id if isinstance(msg_id, str) else None,
        )
        state.consent_requests = [outcome.request if c.id == target.id else c for c in state.consent_requests]
        state.consent_decision = {
            "decision": nl_decision,
            "consent_request_id": target.id,
            "quote_hash": target.quote_hash,
            "expired": outcome.expired,
            "channel": "assistant_message",
            "evidence_message_id": msg_id if isinstance(msg_id, str) else None,
        }
        await persistence.resolve_wait(principal, target.id)
        await persistence.update_session_status(principal, state.session_id, "active")
        state.route = "continue"
        return state

    if isinstance(payload, dict):
        state.consent_decision = dict(payload)
    else:
        state.consent_decision = {"decision": str(payload), "consent_request_id": cr.id, "quote_hash": cr.quote_hash}
    await persistence.resolve_wait(principal, cr.id)
    await persistence.update_session_status(principal, state.session_id, "active")
    state.route = "continue"
    return state


async def external(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    """Pause waiting on an external event (supplier waiver, approval, side message, or refund status)."""
    from opsdesk.agent import conversation, registry, tickets
    from opsdesk.agent.conversation import ReplyPart
    from opsdesk.agent.events import OperationUpdatedEvent, StepCompletedEvent
    from opsdesk.agent.nodes import deterministic_id, execute
    from opsdesk.agent.schemas import AgentStep
    from opsdesk.agent.standins import tools_for_runtime

    waiting_for = state.waiting_external_kind or "supplier"
    correlation_key = state.waiting_external_key or ""
    payload = hooks.interrupt(
        {
            "kind": "external",
            "run_id": state.run_id,
            "waiting_for": waiting_for,
            "correlation_key": correlation_key,
        }
    )
    state.started_at = now()
    principal = state.principal.to_principal()

    if correlation_key:
        await persistence.resolve_wait(principal, correlation_key)
    await persistence.update_session_status(principal, state.session_id, "active")
    state.waiting_external_kind = None
    state.waiting_external_key = None

    event_payload = dict(payload) if isinstance(payload, dict) else {}
    state.external_event_payload = event_payload
    event_type = str(event_payload.get("event_type") or "")
    raw_data = event_payload.get("data")
    data: dict[str, object] = dict(raw_data) if isinstance(raw_data, dict) else {}
    event_id = str(event_payload.get("event_id") or correlation_key or "ext")

    step = AgentStep(
        id=deterministic_id("stp", state.run_id, "external_resume", event_id),
        run_id=state.run_id,
        stage="execute",
        kind="decision",
        name="external_resume",
        summary=f"Resumed on {event_type or 'external event'} ({correlation_key})",
        status="ok",
        latency_ms=0,
        at=now(),
    )
    state.steps.append(step)
    state.step_counter += 1
    await persistence.upsert_step(principal, step)
    hooks.emit(state.session_id, StepCompletedEvent(data=step))

    issue = state.actionable_issue()
    op = state.operations[-1] if state.operations else None
    tools = tools_for_runtime()
    consent_request_id = str((state.consent_decision or {}).get("consent_request_id") or "") or (
        state.consent_requests[-1].id if state.consent_requests else deterministic_id("crq", state.run_id, "ext")
    )

    if event_type == "supply.waiver.decided":
        waiver_id = str(data.get("waiver_id") or state.pending_waiver_id or correlation_key)
        if waiver_id and "supply.get_waiver" in tools:
            w_call = await registry.execute(
                "supply.get_waiver",
                {"waiver_id": waiver_id},
                principal=adapters.supply_principal(principal),
                stage="execute",
                run_id=state.run_id,
                step_id=deterministic_id("stp", state.run_id, "get_waiver_resume", event_id),
                session_id=state.session_id,
                tools=tools,
            )
            state.steps.append(w_call.step)
            state.step_counter += 1
            await persistence.upsert_step(principal, w_call.step)
            hooks.emit(state.session_id, StepCompletedEvent(data=w_call.step))
            waiver_snap = adapters.to_waiver_snapshot(w_call.result.data) if w_call.result.ok else None
            if waiver_snap is not None:
                state.pending_waiver_ref = waiver_snap.waiver_ref
                if waiver_snap.conditions:
                    state.waiver_conditions_text = waiver_snap.conditions

        outcome = str(data.get("outcome") or "").lower()
        waiver_ref = data.get("waiver_ref")
        if isinstance(waiver_ref, str) and waiver_ref.strip():
            state.pending_waiver_ref = waiver_ref.strip()
        conditions_text = data.get("conditions")
        if isinstance(conditions_text, str) and conditions_text.strip():
            state.waiver_conditions_text = conditions_text.strip()

        waiver_ref_label = state.pending_waiver_ref or waiver_id
        if issue is not None and issue.ticket_id:
            cond_part = f" ({state.waiver_conditions_text})" if state.waiver_conditions_text else ""
            await tickets.add_note(
                state,
                hooks,
                ticket_id=issue.ticket_id,
                body=f"Supplier waiver {waiver_ref_label} decided: {outcome or 'info_requested'}{cond_part}.",
                stage="execute",
                key=f"waiver_decided_{event_id}",
            )

        if outcome == "approved":
            state.waiver_outcome = "approved"
            state.waiver_auto_execute = True
            if op is not None:
                return execute._trigger_requote(
                    state,
                    hooks,
                    op=op,
                    consent_request_id=consent_request_id,
                    reason="waiver_approved",
                    close_state="withdrawn",
                )
            state.route = "requote"
            return state

        if outcome == "declined":
            state.waiver_outcome = "declined"
            state.waiver_auto_execute = False
            if op is not None:
                return execute._trigger_requote(
                    state,
                    hooks,
                    op=op,
                    consent_request_id=consent_request_id,
                    reason="waiver_declined",
                    close_state="withdrawn",
                )
            state.route = "requote"
            return state

        state.waiver_outcome = "info_requested"
        state.handoff_reason = "Supplier requested additional information for the waiver; handing off to operations."
        state.route = "handoff"
        return state

    if event_type == "transactions.approval.decided":
        approval_state = str(data.get("state") or "").lower()
        if approval_state == "approved":
            state.approval_outcome = "approved"
            if issue is not None and issue.ticket_id:
                await tickets.add_note(
                    state,
                    hooks,
                    ticket_id=issue.ticket_id,
                    body=f"Internal approval granted ({correlation_key}); proceeding to execute.",
                    stage="execute",
                    key=f"approval_ok_{event_id}",
                )
            if op is not None:
                if "transactions.get_operation" in tools:
                    op_call = await registry.execute(
                        "transactions.get_operation",
                        {"operation_id": op.id},
                        principal=principal,
                        stage="execute",
                        run_id=state.run_id,
                        step_id=deterministic_id("stp", state.run_id, "get_op_resume", event_id),
                        session_id=state.session_id,
                        tools=tools,
                    )
                    state.steps.append(op_call.step)
                    state.step_counter += 1
                    await persistence.upsert_step(principal, op_call.step)
                    hooks.emit(state.session_id, StepCompletedEvent(data=op_call.step))
                    loaded_op = adapters.to_ledger_operation(op_call.result.data) if op_call.result.ok else None
                    if loaded_op is not None:
                        op = loaded_op
                        state.operations = [existing for existing in state.operations if existing.id != op.id] + [op]
                state.consent_decision = {
                    "decision": "approved",
                    "consent_request_id": consent_request_id,
                    "quote_hash": op.quote.quote_hash,
                    "conditions": list(state.conditional_consent_conditions),
                }
            state.route = "execute"
            return state

        state.approval_outcome = "rejected"
        booking_ref = op.booking_ref if op is not None else (state.actionable_booking_ref() or "")
        rej_text = conversation.compose(
            state,
            [
                ReplyPart(
                    kind="approval_rejected",
                    issue_id=issue.id if issue else None,
                    data={"booking_ref": booking_ref},
                )
            ],
        )
        sent = await conversation.say(
            state,
            hooks,
            rej_text,
            key=("approval_rejected", event_id),
            template_fallback=rej_text,
            stage="execute",
        )
        if sent is None:
            return state
        if issue is not None:
            await tickets.add_note(
                state,
                hooks,
                ticket_id=issue.ticket_id,
                body=f"Internal approval rejected ({correlation_key}) for {booking_ref}; operation withdrawn.",
                stage="execute",
                key=f"approval_rej_{event_id}",
            )
            await tickets.update_status(
                state,
                hooks,
                ticket_id=issue.ticket_id,
                status="resolved",
                stage="execute",
                key=f"approval_rej_{event_id}",
                reason="Internal approval rejected",
            )
            issue.status = "resolved"
            await persistence.upsert_issue(principal, issue)
        state.route = "done"
        state.final_status = "completed"
        return state

    if event_type == "transactions.operation.state_changed":
        op_id = str(data.get("operation_id") or correlation_key)
        if op_id and "transactions.get_operation" in tools:
            op_call = await registry.execute(
                "transactions.get_operation",
                {"operation_id": op_id},
                principal=principal,
                stage="execute",
                run_id=state.run_id,
                step_id=deterministic_id("stp", state.run_id, "get_op_confirmed", event_id),
                session_id=state.session_id,
                tools=tools,
            )
            state.steps.append(op_call.step)
            state.step_counter += 1
            await persistence.upsert_step(principal, op_call.step)
            hooks.emit(state.session_id, StepCompletedEvent(data=op_call.step))
            loaded_op = adapters.to_ledger_operation(op_call.result.data) if op_call.result.ok else None
            if loaded_op is not None:
                op = loaded_op
                state.operations = [existing for existing in state.operations if existing.id != op.id] + [op]
                hooks.emit(state.session_id, OperationUpdatedEvent(data=op))
        new_state = op.state if op is not None else str(data.get("to") or "")
        if new_state in ("confirmed", "verified"):
            state.route = "verify"
            return state
        state.handoff_reason = (
            f"Booking operation {op_id} did not confirm (state: {new_state}); handing off to operations."
        )
        state.route = "handoff"
        return state

    if event_type == "supply.side_message.added":
        state.handoff_reason = (
            f"Supplier replied on side conversation {correlation_key}; "
            "handing off to operations to review the supplier update."
        )
        state.route = "handoff"
        return state

    if event_type == "travel.refund.status_changed":
        new_status = str(data.get("to") or "")
        refund_ref = str(data.get("refund_ref") or correlation_key)
        booking_ref = str(data.get("booking_ref") or state.actionable_booking_ref() or "")
        if new_status == "failed":
            state.handoff_reason = f"Refund {refund_ref} transitioned to failed; handing off to operations."
            state.route = "handoff"
            return state
        if issue is not None and issue.id in state.refund_results:
            for rf in state.refund_results[issue.id].get("refunds", []):
                if rf.get("ref") == refund_ref:
                    rf["status"] = new_status
            update_text = conversation.compose(
                state,
                [ReplyPart(kind="refund_status", issue_id=issue.id, ordinal=issue.ordinal)],
            )
            sent = await conversation.say(
                state,
                hooks,
                update_text,
                key=("refund_status_changed", event_id),
                template_fallback=update_text,
                stage="execute",
            )
            if sent is None:
                return state
        elif refund_ref:
            ref_part = f" for booking {booking_ref}" if booking_ref else ""
            update_text = f"Refund {refund_ref}{ref_part} status updated to {new_status}."
            sent = await conversation.say(
                state,
                hooks,
                update_text,
                key=("refund_status_changed", event_id),
                template_fallback=update_text,
                stage="execute",
            )
            if sent is None:
                return state
        if issue is not None:
            await tickets.add_note(
                state,
                hooks,
                ticket_id=issue.ticket_id,
                body=f"Refund {refund_ref} status updated to {new_status}.",
                stage="execute",
                key=f"refund_upd_{event_id}",
            )
            await tickets.update_status(
                state,
                hooks,
                ticket_id=issue.ticket_id,
                status="resolved",
                stage="execute",
                key=f"refund_upd_{event_id}",
                reason=f"Refund {refund_ref} updated to {new_status}",
            )
            issue.status = "resolved"
            await persistence.upsert_issue(principal, issue)
        state.route = "done"
        state.final_status = "completed"
        return state

    state.handoff_reason = f"Received unhandled external event '{event_type}'; handing off to operations."
    state.route = "handoff"
    return state
