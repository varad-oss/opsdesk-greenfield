"""Investigate stage: execute instantiated PlanSteps in dependency order and record sourced Findings."""

from __future__ import annotations

from typing import Any

from opsdesk.agent import handoff_composer, persistence, registry
from opsdesk.agent.casefile import CaseFile, IssueContext, PlanStep
from opsdesk.agent.events import FindingAddedEvent, StageChangedData, StageChangedEvent, StepCompletedEvent
from opsdesk.agent.nodes import NodeHooks, deterministic_id, format_inr
from opsdesk.agent.schemas import Finding
from opsdesk.agent.standins import (
    BookingSnapshot,
    CancellationPolicyOutput,
    PaymentsOutput,
    PolicyRuleSnapshot,
    ReconfirmBookingOutput,
    RefundsOutput,
    SideConversationsOutput,
    tools_for_runtime,
)
from opsdesk.core.money import Money
from opsdesk.core.types import SourceRef

_AUTHORITY_RANK: dict[str, int] = {
    "opsdesk_ledger": 1,
    "booking_system": 2,
    "supplier_system": 3,
    "flight_status": 4,
    "official_advisory": 5,
    "policy_kb": 6,
    "case_history": 7,
    "uploaded_document": 8,
    "agency_statement": 9,
    "web": 10,
}


def _rank_for(source: SourceRef) -> int:
    return _AUTHORITY_RANK.get(source.kind, 6)


def _record_finding_from_step(
    state: CaseFile,
    step: PlanStep,
    data: Any,
    sources: list[SourceRef],
    as_of: Any,
) -> Finding | None:
    issue_id = step.issue_id
    booking_ref = state.booking_ref_by_issue.get(issue_id, "")

    if isinstance(data, CancellationPolicyOutput):
        state.policies[data.booking_ref] = data
        source = (
            sources[0]
            if sources
            else SourceRef(
                kind="booking_system",
                ref=data.booking_ref,
                label=f"Cancellation policy for {data.booking_ref}",
                as_of=as_of,
            )
        )
        return Finding(
            id=deterministic_id("fnd", state.run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=(
                f"Booking {data.booking_ref} is in the '{data.current_tier.label}' cancellation tier "
                f"(charge {format_inr(data.current_tier.charge)})."
            ),
            data={
                "booking_ref": data.booking_ref,
                "policy_version": data.policy_version,
                "current_tier": data.current_tier.label,
                "charge": data.current_tier.charge.model_dump(),
                "hours_until_check_in": data.hours_until_check_in,
                "lcd": data.lcd.isoformat(),
            },
            source=source,
            authority_rank=_rank_for(source),
            confidence=1.0,
        )

    if isinstance(data, PaymentsOutput):
        payments = data.payments
        source = (
            sources[0]
            if sources
            else SourceRef(kind="booking_system", ref=booking_ref, label=f"Payments for {booking_ref}", as_of=as_of)
        )
        total_minor = sum(p.amount.amount_minor for p in payments)
        return Finding(
            id=deterministic_id("fnd", state.run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=(
                f"Booking {booking_ref} has {len(payments)} payment record(s) "
                f"totalling {format_inr(Money(amount_minor=total_minor))}."
            ),
            data={"payments": [p.model_dump(mode="json") for p in payments]},
            source=source,
            authority_rank=_rank_for(source),
            confidence=1.0,
        )

    if isinstance(data, RefundsOutput):
        refunds = data.refunds
        state.refund_results[issue_id] = {
            "booking_ref": booking_ref,
            "refunds": [r.model_dump(mode="json") for r in refunds],
        }
        source = (
            sources[0]
            if sources
            else SourceRef(kind="booking_system", ref=booking_ref, label=f"Refunds for {booking_ref}", as_of=as_of)
        )
        if refunds:
            rf = refunds[0]
            claim = (
                f"Refund {rf.ref} for {rf.booking_ref} ({format_inr(rf.amount)}) is {rf.status} "
                f"({rf.age_days} days since initiation)."
            )
        else:
            claim = f"No refund record found for booking {booking_ref}."
        return Finding(
            id=deterministic_id("fnd", state.run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=claim,
            data={"booking_ref": booking_ref, "refunds": [r.model_dump(mode="json") for r in refunds]},
            source=source,
            authority_rank=_rank_for(source),
            confidence=1.0,
        )

    if isinstance(data, PolicyRuleSnapshot):
        state.policy_rules[data.code] = data.value
        source = (
            sources[0]
            if sources
            else SourceRef(kind="policy_kb", ref=data.code, label=f"Policy rule {data.code}", as_of=as_of)
        )
        return Finding(
            id=deterministic_id("fnd", state.run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=f"Policy rule {data.code} = {data.value}: {data.summary}",
            data={"code": data.code, "value": data.value, "version": data.version},
            source=source,
            authority_rank=_rank_for(source),
            confidence=1.0,
        )

    if isinstance(data, SideConversationsOutput):
        convs = [c.model_dump(mode="json") for c in data.conversations]
        ctx = state.context.setdefault(issue_id, IssueContext())
        ctx.side_conversations = convs
        source = (
            sources[0]
            if sources
            else SourceRef(
                kind="supplier_system",
                ref=booking_ref,
                label=f"Side conversations for {booking_ref}",
                as_of=as_of,
            )
        )
        return Finding(
            id=deterministic_id("fnd", state.run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=f"Found {len(convs)} supplier side conversation(s) for {booking_ref}.",
            data={"booking_ref": booking_ref, "conversations": convs},
            source=source,
            authority_rank=_rank_for(source),
            confidence=1.0,
        )

    if isinstance(data, ReconfirmBookingOutput):
        state.reconfirm_results[issue_id] = data.model_dump(mode="json")
        source = (
            sources[0]
            if sources
            else SourceRef(
                kind="supplier_system",
                ref=data.hotel_confirmation_no or data.booking_ref,
                label=f"Reconfirmation for {data.booking_ref}",
                as_of=as_of,
            )
        )
        conf_note = f" (hotel confirmation {data.hotel_confirmation_no})" if data.hotel_confirmation_no else ""
        return Finding(
            id=deterministic_id("fnd", state.run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=f"Booking {data.booking_ref} at {data.hotel} is {data.status}{conf_note}.",
            data=data.model_dump(mode="json"),
            source=source,
            authority_rank=_rank_for(source),
            confidence=1.0,
        )

    if isinstance(data, BookingSnapshot):
        state.bookings[data.ref] = data
        source = (
            sources[0]
            if sources
            else SourceRef(kind="booking_system", ref=data.ref, label=f"Booking {data.ref}", as_of=as_of)
        )
        return Finding(
            id=deterministic_id("fnd", state.run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=f"Booking {data.ref} ({data.hotel}, {data.city}) status is {data.status}.",
            data={"booking_ref": data.ref, "hotel": data.hotel, "city": data.city, "status": data.status},
            source=source,
            authority_rank=_rank_for(source),
            confidence=1.0,
        )

    return None


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    principal = state.principal.to_principal()
    state.stage = "investigate"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="investigate")))

    if await handoff_composer.check_wall_clock(state, hooks, stage="investigate"):
        return state

    tools = tools_for_runtime()
    step_by_id = {s.id: s for s in state.plan}

    while True:
        if await handoff_composer.check_wall_clock(state, hooks, stage="investigate"):
            return state

        # Mark any pending step whose dependency failed as skipped.
        progressed = False
        for step in state.plan:
            if step.status != "pending":
                continue
            dep_statuses = [step_by_id[dep].status for dep in step.depends_on if dep in step_by_id]
            if any(st == "failed" for st in dep_statuses):
                step.status = "skipped"
                step.reason = "Skipped because an upstream dependency failed."
                progressed = True

        ready = [
            step
            for step in state.plan
            if step.status == "pending"
            and all(step_by_id[dep].status in ("done", "skipped") for dep in step.depends_on if dep in step_by_id)
        ]
        if not ready:
            if not progressed:
                break
            continue

        for step in ready:
            if await handoff_composer.check_wall_clock(state, hooks, stage="investigate"):
                return state

            call = await registry.execute(
                step.tool,
                step.args,
                principal=principal,
                stage="investigate",
                run_id=state.run_id,
                step_id=deterministic_id("stp", state.run_id, "investigate", step.id),
                session_id=state.session_id,
                tools=tools,
            )
            state.steps.append(call.step)
            state.step_counter += 1
            await persistence.upsert_step(principal, call.step)
            hooks.emit(state.session_id, StepCompletedEvent(data=call.step))

            if call.result.ok and call.result.data is not None:
                step.status = "done"
                finding = _record_finding_from_step(
                    state,
                    step,
                    call.result.data,
                    call.result.sources,
                    call.result.as_of,
                )
                if finding is not None:
                    if all(f.id != finding.id for f in state.findings):
                        state.findings.append(finding)
                    await persistence.upsert_finding(principal, finding, state.run_id)
                    hooks.emit(state.session_id, FindingAddedEvent(data=finding))
            else:
                step.status = "failed"
                err_code = call.result.error.code if call.result.error else "error"
                detail = call.result.error.detail if call.result.error else f"Tool {step.tool} failed."
                step.reason = detail
                if err_code not in {"not_found", "validation_failed", "forbidden"}:
                    failures = state.tool_failure_counts.get(step.tool, 0) + 1
                    state.tool_failure_counts[step.tool] = failures
                    if failures >= handoff_composer.REPEATED_TOOL_FAILURE_LIMIT:
                        reason = (
                            f"Tool {step.tool} failed twice after retries ({detail}); "
                            "handing off to an operations specialist."
                        )
                        state.handoff_trigger = "repeated_tool_failure"
                        state.handoff_reason = reason
                        state.trigger_by_issue[step.issue_id] = "repeated_tool_failure"
                        state.handoff_reasons_by_issue[step.issue_id] = reason
                        state.route = "handoff"
                        await handoff_composer.record_guardrail_step(
                            state,
                            hooks,
                            step_id=deterministic_id("stp", state.run_id, "handoff_trigger", "tool_fail", step.tool),
                            stage="investigate",
                            name="handoff_trigger",
                            summary=f"repeated_tool_failure: {reason}",
                            status="error",
                        )
                        return state
                if not step.optional and step.issue_id not in state.handoff_reasons_by_issue:
                    state.handoff_reasons_by_issue[step.issue_id] = detail

    if state.budget.exceeded:
        await handoff_composer.trigger_budget_handoff(state, hooks, stage="investigate")
    else:
        state.route = "continue"
    return state
