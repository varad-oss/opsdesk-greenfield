"""Reason stage: deterministic option generators, `reason.rank`, and `explicit_request_first` guardrail."""

from __future__ import annotations

from collections.abc import Mapping

from opsdesk.agent import adapters, handoff_composer, persistence, reasoner, registry
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.events import (
    OperationUpdatedEvent,
    OptionsPresentedData,
    OptionsPresentedEvent,
    StageChangedData,
    StageChangedEvent,
    StepCompletedEvent,
)
from opsdesk.agent.nodes import NodeHooks, deterministic_id
from opsdesk.agent.reasoner import enforce_requested_cancellation_first
from opsdesk.agent.schemas import CaseIssue
from opsdesk.agent.standins import (
    FindAlternativesOutput,
    tools_for_runtime,
    using_standin_tools,
)
from opsdesk.core.tenancy import Principal
from opsdesk.core.tools import ToolSpec

__all__ = ["enforce_requested_cancellation_first", "run"]


_NOUN = {"name_correction": "name correction", "change_room": "room change", "issue_credit": "agency credit"}
_UNCLEAR_AMENDMENT = {
    "name_correction": (
        "The corrected name for {ref} is not a spelling fix of a booked traveller; "
        "an operations specialist will confirm the change with the hotel."
    ),
    "change_room": "The room type to change to on {ref} was not clear; an operations specialist will follow up.",
    "issue_credit": "The credit amount for {ref} was not clear; an operations specialist will follow up.",
}


async def _ensure_policy_rule(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    principal: Principal,
    tools: Mapping[str, ToolSpec],
    code: str,
    issue_id: str,
) -> None:
    """Fetch a policy rule into `state.policy_rules` if not already loaded during investigate."""
    if code in state.policy_rules or "knowledge.get_policy_rule" not in tools:
        return
    step_suffix = f"r{state.requote_round}" if state.requote_round > 0 else "r0"
    call = await registry.execute(
        "knowledge.get_policy_rule",
        {"code": code},
        principal=principal,
        stage="reason",
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "reason_rule", issue_id, code, step_suffix),
        session_id=state.session_id,
        tools=tools,
    )
    state.steps.append(call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=call.step))
    if call.result.ok and call.result.data is not None:
        rule = adapters.to_policy_rule_snapshot(call.result.data)
        if rule is not None:
            state.policy_rules[rule.code] = rule.value


async def _fetch_alternatives(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    principal: Principal,
    tools: Mapping[str, ToolSpec],
    issue: CaseIssue,
    booking_ref: str,
    target_check_in: str | None = None,
) -> FindAlternativesOutput | None:
    if "travel.find_alternatives" not in tools:
        return None
    spec = tools["travel.find_alternatives"]
    params: dict[str, object] = {"booking_ref": booking_ref}
    if target_check_in:
        date_field = "check_in" if "check_in" in spec.input_model.model_fields else "target_check_in"
        params[date_field] = target_check_in
    step_suffix = f"r{state.requote_round}" if state.requote_round > 0 else "r0"
    call = await registry.execute(
        "travel.find_alternatives",
        params,
        principal=principal,
        stage="reason",
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "reason_alts", issue.id, step_suffix),
        session_id=state.session_id,
        tools=tools,
    )
    state.steps.append(call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=call.step))
    if call.result.ok and call.result.data is not None:
        return adapters.to_alternatives_output(
            call.result.data,
            booking_ref=booking_ref,
            booking=state.bookings.get(booking_ref),
        )
    return None


async def _handle_quote_failure(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    issue: CaseIssue,
    ref: str,
    err_code: str,
    action_label: str,
) -> bool:
    """Record quote failure and return True if the run must immediately return for repeated tool failure."""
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
            return True
    state.handoff_reasons_by_issue[issue.id] = f"Could not quote {action_label} for {ref}."
    state.actionable_issue_id = None
    return False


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

        # 1a. Actionable cancellation -> quote through ledger, generate options, rank, and enforce guardrail.
        if issue.id == state.actionable_issue_id and issue.explicit_request in ("cancel_booking", "cancel_item"):
            if ref not in state.policies:
                state.handoff_reasons_by_issue[issue.id] = f"Could not retrieve cancellation policy for {ref}."
                state.actionable_issue_id = None
                continue

            step_id = (
                deterministic_id("stp", state.run_id, "reason", issue.id)
                if state.requote_round == 0
                else deterministic_id("stp", state.run_id, "reason", issue.id, f"r{state.requote_round}")
            )
            quote_args: dict[str, object] = {
                "operation_type": issue.explicit_request,
                "booking_ref": ref,
                "session_id": state.session_id,
            }
            if state.waiver_outcome == "approved" and state.pending_waiver_ref:
                if using_standin_tools():
                    quote_args["params"] = {
                        "waiver_applied": state.pending_waiver_ref,
                        "conditions_text": (
                            state.waiver_conditions_text or f"Supplier waiver {state.pending_waiver_ref} approved"
                        ),
                    }
                elif state.pending_waiver_id:
                    quote_args["params"] = {"waiver_id": state.pending_waiver_id}
            call = await registry.execute(
                "transactions.quote_operation",
                quote_args,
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

            quoted = adapters.to_quote_output(call.result.data) if call.result.ok else None
            if quoted is None:
                err_code = call.result.error.code if call.result.error else "error"
                if await _handle_quote_failure(
                    state, hooks, issue=issue, ref=ref, err_code=err_code, action_label="cancellation"
                ):
                    return state
                continue
            quote = quoted.quote
            op = quoted.operation
            state.operations = [existing for existing in state.operations if existing.id != op.id] + [op]

            alternatives: FindAlternativesOutput | None = None
            if quote.breakdown.charge.amount_minor > 0:
                has_disruption, rebooking_date, _ = reasoner.extract_disruption_evidence(state)
                if has_disruption:
                    await _ensure_policy_rule(
                        state,
                        hooks,
                        principal=principal,
                        tools=tools,
                        code="waiver.force_majeure.airspace",
                        issue_id=issue.id,
                    )
                    await _ensure_policy_rule(
                        state,
                        hooks,
                        principal=principal,
                        tools=tools,
                        code="retention.date_change.same_rate",
                        issue_id=issue.id,
                    )
                if reasoner.retention_date_change_eligible(state) and (has_disruption or rebooking_date is not None):
                    alternatives = await _fetch_alternatives(
                        state,
                        hooks,
                        principal=principal,
                        tools=tools,
                        issue=issue,
                        booking_ref=ref,
                        target_check_in=rebooking_date,
                    )

            candidates = reasoner.generate_cancellation_options(
                state,
                issue=issue,
                booking_ref=ref,
                quote=quote,
                alternatives=alternatives,
            )
            ranked_options = await reasoner.rank_options_with_model(
                state,
                hooks,
                issue=issue,
                options=candidates,
            )
            if state.budget.exceeded:
                await handoff_composer.trigger_budget_handoff(state, hooks, stage="reason")
                return state
            validated_options = await reasoner.apply_explicit_request_first_guardrail(
                state,
                hooks,
                issue=issue,
                options=ranked_options,
                quote=quote,
            )
            state.options_by_issue[issue.id] = validated_options
            for opt in validated_options:
                await persistence.upsert_option(principal, opt, state.run_id)
            hooks.emit(state.session_id, OperationUpdatedEvent(data=op))
            hooks.emit(
                state.session_id,
                OptionsPresentedEvent(data=OptionsPresentedData(issue_id=issue.id, options=validated_options)),
            )
            continue

        # 1b. Actionable date change -> check alternatives, quote through ledger, emit amend_dates option.
        if issue.id == state.actionable_issue_id and issue.explicit_request == "change_dates":
            target_date = issue.entities.dates[0] if issue.entities.dates else None
            alternatives = await _fetch_alternatives(
                state,
                hooks,
                principal=principal,
                tools=tools,
                issue=issue,
                booking_ref=ref,
                target_check_in=target_date,
            )
            quote_params: dict[str, object] = {}
            if alternatives is not None and alternatives.date_change is not None and alternatives.date_change.available:
                dc = alternatives.date_change
                if using_standin_tools():
                    quote_params["new_check_in"] = dc.new_check_in
                    quote_params["new_check_out"] = dc.new_check_out
                    quote_params["price_difference_minor"] = dc.price_difference.amount_minor
                    quote_params["conditions_text"] = (
                        f"New check-in {dc.new_check_in} to {dc.new_check_out} ({dc.nights} nights)"
                    )
                else:
                    quote_params["check_in"] = dc.new_check_in
            elif target_date:
                quote_params["new_check_in" if using_standin_tools() else "check_in"] = target_date

            step_id = (
                deterministic_id("stp", state.run_id, "reason", issue.id)
                if state.requote_round == 0
                else deterministic_id("stp", state.run_id, "reason", issue.id, f"r{state.requote_round}")
            )
            call = await registry.execute(
                "transactions.quote_operation",
                {
                    "operation_type": "change_dates",
                    "booking_ref": ref,
                    "session_id": state.session_id,
                    "params": quote_params,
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

            quoted = adapters.to_quote_output(call.result.data) if call.result.ok else None
            if quoted is None:
                err_code = call.result.error.code if call.result.error else "error"
                if await _handle_quote_failure(
                    state, hooks, issue=issue, ref=ref, err_code=err_code, action_label="date change"
                ):
                    return state
                continue
            quote = quoted.quote
            op = quoted.operation
            state.operations = [existing for existing in state.operations if existing.id != op.id] + [op]

            options = reasoner.generate_amend_dates_options(
                state,
                issue=issue,
                booking_ref=ref,
                quote=quote,
                alternatives=alternatives,
            )
            state.options_by_issue[issue.id] = options
            for opt in options:
                await persistence.upsert_option(principal, opt, state.run_id)
            hooks.emit(state.session_id, OperationUpdatedEvent(data=op))
            hooks.emit(
                state.session_id,
                OptionsPresentedEvent(data=OptionsPresentedData(issue_id=issue.id, options=options)),
            )
            continue

        # 1c. Actionable name correction, room change or agency credit -> quote through ledger, one option.
        if issue.id == state.actionable_issue_id and issue.explicit_request in reasoner.AMENDMENT_REQUESTS:
            booking = state.bookings.get(ref)
            texts = [m.content for m in state.messages if m.role == "user"]
            params = reasoner.amendment_params(issue, booking.travellers if booking else [], texts)
            if params is None:
                state.handoff_reasons_by_issue[issue.id] = _UNCLEAR_AMENDMENT[issue.explicit_request or ""].format(
                    ref=ref
                )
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
                    "operation_type": issue.explicit_request,
                    "booking_ref": ref,
                    "session_id": state.session_id,
                    "params": params,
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

            quoted = adapters.to_quote_output(call.result.data) if call.result.ok else None
            if quoted is None:
                err_code = call.result.error.code if call.result.error else "error"
                if await _handle_quote_failure(
                    state, hooks, issue=issue, ref=ref, err_code=err_code, action_label=_NOUN[issue.explicit_request]
                ):
                    return state
                continue
            op = quoted.operation
            state.operations = [existing for existing in state.operations if existing.id != op.id] + [op]
            options = reasoner.generate_amendment_options(state, issue=issue, booking_ref=ref, quote=quoted.quote)
            state.options_by_issue[issue.id] = options
            for opt in options:
                await persistence.upsert_option(principal, opt, state.run_id)
            hooks.emit(state.session_id, OperationUpdatedEvent(data=op))
            hooks.emit(
                state.session_id,
                OptionsPresentedEvent(data=OptionsPresentedData(issue_id=issue.id, options=options)),
            )
            continue

        # 2. Reconfirmation -> emit reconfirm option from supplier reconfirmation result.
        if issue.intent_code == "reconfirmation" and issue.id in state.reconfirm_results:
            options, handoff_reason = reasoner.generate_reconfirm_options(
                state,
                issue=issue,
                booking_ref=ref,
            )
            if options:
                state.options_by_issue[issue.id] = options
                for opt in options:
                    await persistence.upsert_option(principal, opt, state.run_id)
                hooks.emit(
                    state.session_id,
                    OptionsPresentedEvent(data=OptionsPresentedData(issue_id=issue.id, options=options)),
                )
            elif handoff_reason:
                state.handoff_reasons_by_issue[issue.id] = handoff_reason
            continue

        # 3. Refund status -> compare against SLA rule & supplier silence threshold.
        if issue.intent_code == "refund_status" and issue.id in state.refund_results:
            options, handoff_reason, supplier_silent, silent_hours = reasoner.generate_refund_options(
                state,
                issue=issue,
                booking_ref=ref,
                silence_threshold=silence_threshold,
            )
            if options:
                state.options_by_issue[issue.id] = options
                for opt in options:
                    await persistence.upsert_option(principal, opt, state.run_id)
                hooks.emit(
                    state.session_id,
                    OptionsPresentedEvent(data=OptionsPresentedData(issue_id=issue.id, options=options)),
                )
            if supplier_silent and handoff_reason:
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
            if handoff_reason:
                state.handoff_reasons_by_issue[issue.id] = handoff_reason
            continue

        # 3b. Invoice request -> booking verified; converse delivers grounded GST invoice confirmation.
        if issue.intent_code == "invoice_request" and ref in state.bookings:
            continue

        # 4. Any other planned intent (special_assistance, etc.) routes to handoff.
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
