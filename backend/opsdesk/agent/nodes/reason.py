"""Reason stage: quote cancellations, evaluate refund SLA & reconfirmations, and emit ResolutionOptions."""

from __future__ import annotations

from opsdesk.agent import handoff_composer, persistence, registry
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.events import (
    OperationUpdatedEvent,
    OptionsPresentedData,
    OptionsPresentedEvent,
    StageChangedData,
    StageChangedEvent,
    StepCompletedEvent,
)
from opsdesk.agent.nodes import NodeHooks, deterministic_id, format_inr
from opsdesk.agent.schemas import CaseIssue, LedgerQuote, ResolutionOption
from opsdesk.agent.standins import QuoteOperationOutput, tools_for_runtime
from opsdesk.core.errors import ProblemError
from opsdesk.core.money import Money


def enforce_requested_cancellation_first(
    issue: CaseIssue,
    options: list[ResolutionOption],
    quote: LedgerQuote | None = None,
) -> list[ResolutionOption]:
    """Guardrail `cancellation.explicit_request_first`:
    When the explicit request is a cancellation, rank 1 must be that cancellation with its exact quote.
    """
    if issue.explicit_request not in ("cancel_booking", "cancel_item"):
        return sorted(options, key=lambda o: o.rank)

    requested = [o for o in options if o.kind == "cancel" and o.is_requested_action and not o.is_retention_offer]
    if not requested:
        raise ProblemError(
            "policy_violation",
            detail="Explicit cancellation request must include the requested cancellation option.",
        )

    primary = sorted(requested, key=lambda o: o.rank)[0]
    if quote is not None:
        if primary.charge is None or primary.charge.amount_minor != quote.breakdown.charge.amount_minor:
            raise ProblemError(
                "policy_violation",
                detail="Requested cancellation option charge must match the ledger quote exactly.",
            )

    others = [o for o in sorted(options, key=lambda o: o.rank) if o.id != primary.id]
    ordered = [primary, *others]
    return [opt.model_copy(update={"rank": idx + 1}) for idx, opt in enumerate(ordered)]


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    principal = state.principal.to_principal()
    state.stage = "reason"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="reason")))

    if await handoff_composer.check_wall_clock(state, hooks, stage="reason"):
        return state

    tools = tools_for_runtime()
    silence_threshold = float(
        state.policy_rules.get("supplier.silence.escalation_hours", handoff_composer.DEFAULT_SUPPLIER_SILENCE_HOURS)
    )

    for issue in state.issues:
        ref = state.booking_ref_by_issue.get(issue.id)
        if not ref:
            continue

        # On requote rounds, only re-quote the actionable issue; non-actionable issues are already settled.
        if state.requote_round > 0 and issue.id != state.actionable_issue_id:
            continue

        # Trigger: low confidence -> hand off and escalate.
        issue_conf = state.confidence_by_issue.get(issue.id)
        if issue_conf is None:
            issue_findings = [f for f in state.findings if f.issue_id == issue.id]
            if issue_findings:
                issue_conf = sum(f.confidence for f in issue_findings) / len(issue_findings)
        if issue_conf is not None and issue_conf < handoff_composer.LOW_CONFIDENCE_THRESHOLD:
            reason = (
                f"Low confidence ({issue_conf:.2f} below {handoff_composer.LOW_CONFIDENCE_THRESHOLD:.2f}) "
                f"for booking {ref}; escalating for human review."
            )
            state.trigger_by_issue[issue.id] = "low_confidence"
            state.handoff_reasons_by_issue[issue.id] = reason
            if state.actionable_issue_id == issue.id:
                state.actionable_issue_id = None
            await handoff_composer.record_guardrail_step(
                state,
                hooks,
                step_id=deterministic_id("stp", state.run_id, "handoff_trigger", "low_conf", issue.id),
                stage="reason",
                name="handoff_trigger",
                summary=f"low_confidence: {reason}",
                status="error",
            )
            continue

        # Trigger: policy outside authority -> hand off and escalate.
        if issue.explicit_request == "apply_waiver" or bool(state.policy_rules.get("policy.outside_authority")):
            reason = (
                f"Policy outside automated authority for booking {ref}; "
                "escalating to a supervisor for exception review."
            )
            state.trigger_by_issue[issue.id] = "policy_outside_authority"
            state.handoff_reasons_by_issue[issue.id] = reason
            if state.actionable_issue_id == issue.id:
                state.actionable_issue_id = None
            await handoff_composer.record_guardrail_step(
                state,
                hooks,
                step_id=deterministic_id("stp", state.run_id, "handoff_trigger", "policy_auth", issue.id),
                stage="reason",
                name="handoff_trigger",
                summary=f"policy_outside_authority: {reason}",
                status="error",
            )
            continue

        # 1. Actionable cancellation -> quote through ledger.
        if issue.id == state.actionable_issue_id:
            if ref not in state.policies:
                state.handoff_reasons_by_issue[issue.id] = f"Could not retrieve cancellation policy for {ref}."
                state.actionable_issue_id = None
                continue

            step_id = (
                deterministic_id("stp", state.run_id, "reason", issue.id)
                if state.requote_round == 0
                else deterministic_id("stp", state.run_id, "reason", issue.id, f"r{state.requote_round}")
            )
            call = await registry.execute(
                "transactions.quote_operation",
                {
                    "operation_type": "cancel_booking",
                    "booking_ref": ref,
                    "session_id": state.session_id,
                },
                principal=principal,
                stage="reason",
                run_id=state.run_id,
                step_id=step_id,
                session_id=state.session_id,
                tools=tools,
            )
            state.steps.append(call.step)
            state.step_counter += 1
            await persistence.upsert_step(principal, call.step)
            hooks.emit(state.session_id, StepCompletedEvent(data=call.step))

            if not call.result.ok or not isinstance(call.result.data, QuoteOperationOutput):
                err_code = call.result.error.code if call.result.error else "error"
                if err_code not in {"not_found", "validation_failed", "forbidden"}:
                    failures = state.tool_failure_counts.get("transactions.quote_operation", 0) + 1
                    state.tool_failure_counts["transactions.quote_operation"] = failures
                    if failures >= handoff_composer.REPEATED_TOOL_FAILURE_LIMIT:
                        reason = f"Tool transactions.quote_operation failed twice after retries for {ref}."
                        state.handoff_trigger = "repeated_tool_failure"
                        state.handoff_reason = reason
                        state.trigger_by_issue[issue.id] = "repeated_tool_failure"
                        state.handoff_reasons_by_issue[issue.id] = reason
                        state.actionable_issue_id = None
                        state.route = "handoff"
                        await handoff_composer.record_guardrail_step(
                            state,
                            hooks,
                            step_id=deterministic_id("stp", state.run_id, "handoff_trigger", "tool_fail", "quote"),
                            stage="reason",
                            name="handoff_trigger",
                            summary=f"repeated_tool_failure: {reason}",
                            status="error",
                        )
                        return state
                state.handoff_reasons_by_issue[issue.id] = f"Could not quote cancellation for {ref}."
                state.actionable_issue_id = None
                continue

            quoted = call.result.data
            quote = quoted.quote
            op = quoted.operation
            state.operations = [existing for existing in state.operations if existing.id != op.id] + [op]

            option = ResolutionOption(
                id=deterministic_id("rop", state.run_id, issue.id, "cancel"),
                issue_id=issue.id,
                kind="cancel",
                title=f"Cancel {ref} under policy ({quote.policy_tier_label})",
                explanation=(
                    f"Cancels booking {ref} under the {quote.policy_tier_label} tier: "
                    f"charge {format_inr(quote.breakdown.charge)}, refund {format_inr(quote.breakdown.refund)}."
                ),
                quote_id=quote.id,
                charge=quote.breakdown.charge,
                is_requested_action=True,
                is_retention_offer=False,
                recommended=True,
                rank=1,
            )
            validated_options = enforce_requested_cancellation_first(issue, [option], quote=quote)
            state.options_by_issue[issue.id] = validated_options
            for opt in validated_options:
                await persistence.upsert_option(principal, opt, state.run_id)
            hooks.emit(state.session_id, OperationUpdatedEvent(data=op))
            hooks.emit(
                state.session_id,
                OptionsPresentedEvent(data=OptionsPresentedData(issue_id=issue.id, options=validated_options)),
            )
            continue

        # 2. Reconfirmation -> emit reconfirm option from supplier reconfirmation result.
        if issue.intent_code == "reconfirmation" and issue.id in state.reconfirm_results:
            reconf = state.reconfirm_results[issue.id]
            status = reconf.get("status")
            conf_no = reconf.get("hotel_confirmation_no")
            hotel = reconf.get("hotel", "")
            if status == "confirmed" and conf_no:
                opt = ResolutionOption(
                    id=deterministic_id("rop", state.run_id, issue.id, "reconfirm"),
                    issue_id=issue.id,
                    kind="reconfirm",
                    title=f"Confirmed: {ref} ({conf_no})",
                    explanation=f"Booking {ref} at {hotel} is confirmed with hotel confirmation number {conf_no}.",
                    is_requested_action=True,
                    is_retention_offer=False,
                    recommended=True,
                    rank=1,
                )
                state.options_by_issue[issue.id] = [opt]
                await persistence.upsert_option(principal, opt, state.run_id)
                hooks.emit(
                    state.session_id,
                    OptionsPresentedEvent(data=OptionsPresentedData(issue_id=issue.id, options=[opt])),
                )
            else:
                state.handoff_reasons_by_issue[issue.id] = (
                    f"Booking {ref} could not be confirmed automatically (status: {status})."
                )
            continue

        # 3. Refund status -> compare against SLA rule & supplier silence threshold.
        if issue.intent_code == "refund_status" and issue.id in state.refund_results:
            refunds = state.refund_results[issue.id].get("refunds", [])
            sla_days = int(state.policy_rules.get("refund.sla.days", 7))
            if not refunds:
                state.handoff_reasons_by_issue[issue.id] = f"No refund record found for booking {ref}."
                continue

            rf = refunds[0]
            rf_ref = str(rf.get("ref", ""))
            rf_status = str(rf.get("status", "unknown"))
            age_days = int(rf.get("age_days", 0))
            raw_amount = rf.get("amount") or {}
            amount = Money(
                amount_minor=int(raw_amount.get("amount_minor", 0)),
                currency=str(raw_amount.get("currency", "INR")),
            )
            amount_text = format_inr(amount)

            ctx = state.context.get(issue.id)
            silent_hours = max(
                (
                    float(c.get("hours_since_supplier_reply") or 0)
                    for c in (ctx.side_conversations if ctx else [])
                    if c.get("status") != "closed"
                ),
                default=0.0,
            )
            supplier_silent = silent_hours > silence_threshold
            overdue = rf_status != "settled" and age_days > sla_days
            needs_handoff = overdue or (rf_status != "settled" and supplier_silent) or rf_status == "failed"

            opt = ResolutionOption(
                id=deterministic_id("rop", state.run_id, issue.id, "refund_chase"),
                issue_id=issue.id,
                kind="refund_chase",
                title=f"Refund {rf_ref}: {rf_status} ({age_days} days)",
                explanation=(
                    f"Refund {rf_ref} for {ref} ({amount_text}) is {rf_status} at {age_days} days "
                    f"against the {sla_days}-day SLA."
                ),
                is_requested_action=True,
                is_retention_offer=False,
                recommended=True,
                rank=1,
            )
            state.options_by_issue[issue.id] = [opt]
            await persistence.upsert_option(principal, opt, state.run_id)
            hooks.emit(
                state.session_id,
                OptionsPresentedEvent(data=OptionsPresentedData(issue_id=issue.id, options=[opt])),
            )

            if needs_handoff:
                reasons: list[str] = []
                if overdue:
                    reasons.append(f"exceeding the {sla_days}-day SLA")
                if supplier_silent:
                    reasons.append(
                        f"supplier unresponsive for {silent_hours:g} hours (threshold: {silence_threshold:g} hours)"
                    )
                    state.trigger_by_issue[issue.id] = "supplier_silence"
                    await handoff_composer.record_guardrail_step(
                        state,
                        hooks,
                        step_id=deterministic_id("stp", state.run_id, "handoff_trigger", "silence", issue.id),
                        stage="reason",
                        name="handoff_trigger",
                        summary=(
                            f"supplier_silence: {ref} supplier unresponsive for {silent_hours:g}h "
                            f"(threshold {silence_threshold:g}h)"
                        ),
                        status="error",
                    )
                if rf_status == "failed":
                    reasons.append("refund failed")
                reason_suffix = ", ".join(reasons)
                state.handoff_reasons_by_issue[issue.id] = (
                    f"Refund {rf_ref} ({amount_text}) is {rf_status} for {age_days} days ({reason_suffix})."
                )
            continue

        # 4. Any other planned intent (amendment_dates, special_assistance, etc.) routes to handoff.
        if issue.id not in state.handoff_reasons_by_issue:
            label = issue.intent_code.replace("_", " ")
            state.handoff_reasons_by_issue[issue.id] = (
                f"Request ({label}) for booking {ref} requires follow-up by an operations specialist."
            )

    if state.budget.exceeded:
        await handoff_composer.trigger_budget_handoff(state, hooks, stage="reason")
    else:
        state.route = "continue"
    return state
