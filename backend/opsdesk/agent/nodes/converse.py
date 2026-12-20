"""Converse stage: settle info/within-SLA issues, hand off overdue/unsupported issues, and request consent."""

from __future__ import annotations

import time

from opsdesk.agent import consent as consent_mgr
from opsdesk.agent import conversation, persistence, tickets
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.conversation import ReplyPart
from opsdesk.agent.events import (
    ConsentRequestedEvent,
    RunWaitingData,
    RunWaitingEvent,
    StageChangedData,
    StageChangedEvent,
    StepCompletedEvent,
)
from opsdesk.agent.nodes import NodeHooks, deterministic_id, format_inr, handoff
from opsdesk.agent.schemas import AgentStep
from opsdesk.core.money import Money
from opsdesk.core.time import now


def _max_charge_satisfied(conditions: list[dict[str, object]], charge_minor: int) -> bool:
    for cond in conditions:
        if cond.get("type") == "max_charge":
            val = cond.get("value")
            if isinstance(val, dict) and isinstance(val.get("amount_minor"), int):
                if charge_minor > val["amount_minor"]:
                    return False
    return True


async def _settle_non_actionable_issues(state: CaseFile, hooks: NodeHooks) -> dict[str, ReplyPart]:
    """Resolve or hand off every issue other than `state.actionable_issue_id`, returning per-issue ReplyParts."""
    principal = state.principal.to_principal()
    parts: dict[str, ReplyPart] = {}

    for item in state.issues:
        if item.id == state.actionable_issue_id:
            continue

        # Reconfirmation resolved cleanly (no hand-off).
        if (
            item.intent_code == "reconfirmation"
            and item.id in state.reconfirm_results
            and item.id not in state.handoff_reasons_by_issue
            and state.reconfirm_results[item.id].get("status") == "confirmed"
            and state.reconfirm_results[item.id].get("hotel_confirmation_no")
        ):
            tid = await tickets.ensure_ticket(state, hooks, issue=item, stage="converse")
            conf_no = str(state.reconfirm_results[item.id].get("hotel_confirmation_no", ""))
            ref = state.booking_ref_by_issue.get(item.id, "")
            await tickets.add_note(
                state,
                hooks,
                ticket_id=tid,
                body=f"Reconfirmed booking {ref} with supplier; hotel confirmation number {conf_no}.",
                stage="converse",
                key="reconfirmed",
            )
            await tickets.update_status(
                state,
                hooks,
                ticket_id=tid,
                status="resolved",
                stage="converse",
                key="reconfirmed",
                reason=f"Reconfirmed with supplier ({conf_no})",
            )
            item.status = "resolved"
            await persistence.upsert_issue(principal, item)
            parts[item.id] = ReplyPart(kind="reconfirmation", issue_id=item.id, ordinal=item.ordinal)
            continue

        # Refund status within SLA resolved cleanly (no hand-off).
        if (
            item.intent_code == "refund_status"
            and item.id in state.refund_results
            and item.id not in state.handoff_reasons_by_issue
            and state.refund_results[item.id].get("refunds")
        ):
            tid = await tickets.ensure_ticket(state, hooks, issue=item, stage="converse")
            rf = state.refund_results[item.id]["refunds"][0]
            rf_ref = str(rf.get("ref", ""))
            rf_status = str(rf.get("status", "processing"))
            age_days = int(rf.get("age_days", 0))
            from datetime import timedelta

            from opsdesk.agent import followups

            sla_days = followups.policy_int(state.policy_rules, "refund.sla.days", 7)
            raw_amt = rf.get("amount") or {}
            amt = Money(
                amount_minor=int(raw_amt.get("amount_minor", 0)),
                currency=str(raw_amt.get("currency", "INR")),
            )
            await tickets.add_note(
                state,
                hooks,
                ticket_id=tid,
                body=(
                    f"Refund {rf_ref} ({format_inr(amt)}) is {rf_status} "
                    f"({age_days} days elapsed against {sla_days}-day SLA)."
                ),
                stage="converse",
                key="refund_within_sla",
            )
            await tickets.update_status(
                state,
                hooks,
                ticket_id=tid,
                status="resolved",
                stage="converse",
                key="refund_within_sla",
                reason=f"Refund {rf_ref} within SLA ({rf_status})",
            )
            if tid and rf_status.lower() not in ("settled", "completed"):
                remaining_days = max(1, sla_days - age_days)
                await followups.schedule_for_issue(
                    state,
                    hooks,
                    ticket_id=tid,
                    due_at=now() + timedelta(days=remaining_days),
                    check="refund_status",
                    stage="converse",
                    key=f"refund_sla_{rf_ref or item.ordinal}",
                )
            item.status = "resolved"
            await persistence.upsert_issue(principal, item)
            parts[item.id] = ReplyPart(kind="refund_status", issue_id=item.id, ordinal=item.ordinal)
            continue

        # Invoice request resolved cleanly (no hand-off).
        if (
            item.intent_code == "invoice_request"
            and item.id not in state.handoff_reasons_by_issue
            and state.booking_ref_by_issue.get(item.id) in state.bookings
        ):
            tid = await tickets.ensure_ticket(state, hooks, issue=item, stage="converse")
            ref = state.booking_ref_by_issue[item.id]
            booking = state.bookings[ref]
            await tickets.add_note(
                state,
                hooks,
                ticket_id=tid,
                body=(
                    f"GST tax invoice request logged for booking {ref} "
                    f"({booking.hotel}, {booking.city}; paid {format_inr(booking.paid)}) for accounts follow-up."
                ),
                stage="converse",
                key="invoice_request",
            )
            await tickets.update_status(
                state,
                hooks,
                ticket_id=tid,
                status="resolved",
                stage="converse",
                key="invoice_request",
                reason=f"GST invoice request logged with booking details for {ref}",
            )
            item.status = "resolved"
            await persistence.upsert_issue(principal, item)
            parts[item.id] = ReplyPart(kind="invoice_request", issue_id=item.id, ordinal=item.ordinal)
            continue

        # Overdue refund, unconfirmed reconfirmation, secondary cancellation, or unsupported intent -> hand off.
        reason = state.handoff_reasons_by_issue.get(item.id) or (
            f"Request ({item.intent_code.replace('_', ' ')}) requires follow-up by an operations specialist."
        )
        await handoff.create_brief_for_issue(state, hooks, issue=item, reason=reason, stage="converse")
        parts[item.id] = ReplyPart(kind="handoff", issue_id=item.id, ordinal=item.ordinal, data={"reason": reason})

    return parts


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    started = time.perf_counter()
    principal = state.principal.to_principal()
    state.stage = "converse"

    actionable = state.actionable_issue()
    ref = state.actionable_booking_ref()
    op = state.operations[-1] if state.operations else None
    booking = state.bookings.get(ref) if ref else None
    has_actionable = actionable is not None and ref is not None and op is not None and booking is not None

    if not state.consent_prompted:
        hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="converse")))

        is_requote = state.requote_round > 0 and state.prior_consent_request_id is not None
        other_parts = {} if is_requote else await _settle_non_actionable_issues(state, hooks)

        if has_actionable:
            assert actionable is not None and ref is not None and op is not None and booking is not None
            quote = op.quote
            cr_id = deterministic_id("crq", state.run_id, op.id)
            charge_text = format_inr(quote.breakdown.charge)
            booking_label = f"{ref} ({booking.hotel}, {booking.city})"
            offer_waiver = (
                any(o.kind == "waiver_then_cancel" for o in state.options_by_issue.get(actionable.id, []))
                and state.waiver_outcome is None
            )
            actionable_tid = await tickets.ensure_ticket(state, hooks, issue=actionable, stage="converse")

            # Conditional consent satisfied after supplier waiver approval -> auto-execute ₹0 quote directly.
            if (
                state.waiver_auto_execute
                and quote.breakdown.waiver_applied
                and _max_charge_satisfied(state.conditional_consent_conditions, quote.breakdown.charge.amount_minor)
            ):
                old_cr = next((c for c in state.consent_requests if c.id == state.prior_consent_request_id), None)
                superseded_old = None
                if old_cr is not None:
                    superseded_old, new_cr = consent_mgr.supersede(
                        old_cr,
                        op,
                        request_id=cr_id,
                        booking_label=booking_label,
                    )
                else:
                    new_cr = consent_mgr.create_request(
                        op,
                        session_id=state.session_id,
                        issue_id=actionable.id,
                        request_id=cr_id,
                        booking_label=booking_label,
                    )
                approved_cr = new_cr.model_copy(update={"state": "approved"})
                if superseded_old is not None:
                    state.consent_requests = [
                        superseded_old if c.id == superseded_old.id else c
                        for c in state.consent_requests
                        if c.id != cr_id
                    ] + [approved_cr]
                    await persistence.upsert_consent_request(principal, superseded_old)
                    hooks.emit(state.session_id, ConsentRequestedEvent(data=superseded_old))
                else:
                    state.consent_requests = [c for c in state.consent_requests if c.id != cr_id] + [approved_cr]
                await persistence.upsert_consent_request(principal, approved_cr)
                hooks.emit(state.session_id, ConsentRequestedEvent(data=approved_cr))

                await tickets.add_note(
                    state,
                    hooks,
                    ticket_id=actionable_tid,
                    body=(
                        f"Conditional consent satisfied after supplier waiver {quote.breakdown.waiver_applied} "
                        f"for {ref}; requoted charge is {charge_text}. Proceeding to execute."
                    ),
                    stage="converse",
                    key=f"waiver_auto_r{state.requote_round}",
                )

                step = AgentStep(
                    id=deterministic_id("stp", state.run_id, "converse", "waiver_auto", f"r{state.requote_round}"),
                    run_id=state.run_id,
                    stage="converse",
                    kind="decision",
                    name="converse",
                    summary=(
                        f"Conditional consent satisfied after waiver {quote.breakdown.waiver_applied}; "
                        f"proceeding to execute ({charge_text})"
                    ),
                    status="ok",
                    latency_ms=round((time.perf_counter() - started) * 1000),
                    at=now(),
                )
                state.steps.append(step)
                state.step_counter += 1
                await persistence.upsert_step(principal, step)
                hooks.emit(state.session_id, StepCompletedEvent(data=step))

                state.consent_decision = {
                    "decision": "approved",
                    "consent_request_id": approved_cr.id,
                    "quote_hash": quote.quote_hash,
                    "conditions": list(state.conditional_consent_conditions),
                }
                state.waiver_auto_execute = False
                state.consent_prompted = True
                state.prior_quote = None
                state.prior_consent_request_id = None
                state.requote_reason = None
                state.route = "execute"
                return state

            state.waiver_auto_execute = False

            superseded_old = None
            if is_requote:
                old_cr = next((c for c in state.consent_requests if c.id == state.prior_consent_request_id), None)
                if old_cr is not None:
                    superseded_old, consent = consent_mgr.supersede(
                        old_cr,
                        op,
                        request_id=cr_id,
                        booking_label=booking_label,
                    )
                else:
                    consent = consent_mgr.create_request(
                        op,
                        session_id=state.session_id,
                        issue_id=actionable.id,
                        request_id=cr_id,
                        booking_label=booking_label,
                        offer_waiver_condition=offer_waiver,
                    )

                reply_parts = [
                    ReplyPart(
                        kind="requote",
                        issue_id=actionable.id,
                        ordinal=actionable.ordinal,
                        data={"booking_ref": ref, "requote_reason": state.requote_reason},
                    )
                ]
                msg_key: str | tuple[str, ...] = ("converse", f"r{state.requote_round}")
                step_id = deterministic_id("stp", state.run_id, "converse", actionable.id, f"r{state.requote_round}")
                step_summary = f"Superseded prior quote and requested consent {cr_id} ({charge_text})"
            else:
                consent = consent_mgr.create_request(
                    op,
                    session_id=state.session_id,
                    issue_id=actionable.id,
                    request_id=cr_id,
                    booking_label=booking_label,
                    offer_waiver_condition=offer_waiver,
                )

                reply_parts = []
                for item in state.issues:
                    if item.id == actionable.id:
                        reply_parts.append(
                            ReplyPart(
                                kind="consent_ask",
                                issue_id=actionable.id,
                                ordinal=actionable.ordinal,
                                data={"booking_ref": ref},
                            )
                        )
                    elif item.id in other_parts:
                        reply_parts.append(other_parts[item.id])
                msg_key = "converse"
                step_id = deterministic_id("stp", state.run_id, "converse", actionable.id)
                op_label = "date change" if op.type == "change_dates" else "cancellation"
                step_summary = f"Presented {op_label} quote ({charge_text}) and requested consent {cr_id}"

            composed, template_only = await conversation.compose_with_prose(
                state,
                hooks,
                reply_parts,
                stage="converse",
                key=msg_key,
            )
            sent = await conversation.say(
                state,
                hooks,
                composed,
                key=msg_key,
                template_fallback=template_only,
                stage="converse",
            )
            if sent is None:
                return state

            await tickets.add_note(
                state,
                hooks,
                ticket_id=actionable_tid,
                body=(
                    f"Presented {op.type.replace('_', ' ')} quote for {ref}: "
                    f"charge {charge_text} (tier: {quote.policy_tier_label}); "
                    f"awaiting agency consent ({cr_id})."
                ),
                stage="converse",
                key=f"quote_r{state.requote_round}",
            )

            step = AgentStep(
                id=step_id,
                run_id=state.run_id,
                stage="converse",
                kind="decision",
                name="converse",
                summary=step_summary,
                status="ok",
                latency_ms=round((time.perf_counter() - started) * 1000),
                at=now(),
            )
            state.steps.append(step)
            state.step_counter += 1
            await persistence.upsert_step(principal, step)
            hooks.emit(state.session_id, StepCompletedEvent(data=step))

            if superseded_old is not None:
                state.consent_requests = [
                    superseded_old if c.id == superseded_old.id else c for c in state.consent_requests if c.id != cr_id
                ] + [consent]
                await persistence.upsert_consent_request(principal, superseded_old)
                hooks.emit(state.session_id, ConsentRequestedEvent(data=superseded_old))
            else:
                state.consent_requests = [c for c in state.consent_requests if c.id != cr_id] + [consent]
            await persistence.upsert_consent_request(principal, consent)

            actionable.status = "awaiting_user"
            await persistence.upsert_issue(principal, actionable)
            await persistence.update_session_status(principal, state.session_id, "waiting_user")
            await persistence.register_wait(principal, state.run_id, "user", cr_id)

            state.consent_prompted = True
            state.prior_quote = None
            state.prior_consent_request_id = None
            state.requote_reason = None
            state.final_status = "waiting_user"

            hooks.emit(state.session_id, ConsentRequestedEvent(data=consent))
            hooks.emit(
                state.session_id,
                RunWaitingEvent(
                    data=RunWaitingData(
                        run_id=state.run_id,
                        waiting_for="user",
                        detail="Waiting for agency consent decision",
                    )
                ),
            )
            state.route = "continue"
            return state

        # No actionable cancellation -> reply directly and finish without consent interrupt.
        ordered_parts = [other_parts[item.id] for item in state.issues if item.id in other_parts]
        if not ordered_parts:
            state.route = "handoff"
            state.handoff_reason = "No response could be assembled for the request."
            return state

        composed, template_only = await conversation.compose_with_prose(
            state,
            hooks,
            ordered_parts,
            stage="converse",
            key="converse",
        )
        sent = await conversation.say(
            state,
            hooks,
            composed,
            key="converse",
            template_fallback=template_only,
            stage="converse",
        )
        if sent is None:
            return state

        step = AgentStep(
            id=deterministic_id("stp", state.run_id, "converse", "complete"),
            run_id=state.run_id,
            stage="converse",
            kind="decision",
            name="converse",
            summary=f"Delivered grounded response for {len(state.issues)} issue(s) without consent wait",
            status="ok",
            latency_ms=round((time.perf_counter() - started) * 1000),
            at=now(),
        )
        state.steps.append(step)
        state.step_counter += 1
        await persistence.upsert_step(principal, step)
        hooks.emit(state.session_id, StepCompletedEvent(data=step))

        all_handed_off = bool(state.issues) and all(i.status == "handed_off" for i in state.issues)
        state.stage = "done"
        state.route = "done"
        state.final_status = "handed_off" if all_handed_off else "completed"
        return state

    state.route = "continue" if has_actionable else "done"
    return state


async def remind_consent(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    """Ask the user to use the pending consent card after an ambiguous chat message during a consent wait."""
    principal = state.principal.to_principal()
    state.stage = "converse"
    template_text = conversation.compose(state, [ReplyPart(kind="consent_remind")])
    sent = await conversation.say(
        state,
        hooks,
        template_text,
        key=("consent_remind", str(state.consent_remind_count)),
        template_fallback=template_text,
        stage="converse",
    )
    if sent is None:
        return state

    await persistence.update_session_status(principal, state.session_id, "waiting_user")
    hooks.emit(
        state.session_id,
        RunWaitingEvent(
            data=RunWaitingData(
                run_id=state.run_id,
                waiting_for="user",
                detail="Waiting for agency consent decision",
            )
        ),
    )
    state.route = "continue"
    return state
