"""Investigate stage: read cancellation policy for the actionable issue and record a sourced Finding."""

from __future__ import annotations

from opsdesk.agent import persistence, registry
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.events import FindingAddedEvent, StageChangedData, StageChangedEvent, StepCompletedEvent
from opsdesk.agent.nodes import NodeHooks, deterministic_id, format_inr
from opsdesk.agent.schemas import Finding
from opsdesk.agent.standins import CancellationPolicyOutput, tools_for_runtime
from opsdesk.core.types import SourceRef


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    principal = state.principal.to_principal()
    state.stage = "investigate"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="investigate")))

    issue = state.actionable_issue()
    ref = state.actionable_booking_ref()
    if ref is None or issue is None:
        state.route = "handoff"
        state.handoff_reason = "No target booking available to investigate."
        return state

    call = await registry.execute(
        "travel.get_cancellation_policy",
        {"booking_ref": ref},
        principal=principal,
        stage="investigate",
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "investigate", ref),
        session_id=state.session_id,
        tools=tools_for_runtime(),
    )
    state.steps.append(call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=call.step))

    if not call.result.ok or not isinstance(call.result.data, CancellationPolicyOutput):
        state.route = "handoff"
        state.handoff_reason = f"Could not retrieve cancellation policy for {ref}."
        return state

    policy = call.result.data
    state.policies[ref] = policy
    source = (
        call.result.sources[0]
        if call.result.sources
        else SourceRef(
            kind="booking_system",
            ref=ref,
            label=f"Cancellation policy for {ref}",
            as_of=call.result.as_of,
        )
    )
    finding = Finding(
        id=deterministic_id("fnd", state.run_id, issue.id, "policy"),
        issue_id=issue.id,
        claim=(
            f"Booking {ref} is in the '{policy.current_tier.label}' cancellation tier "
            f"(charge {format_inr(policy.current_tier.charge)})."
        ),
        data={
            "booking_ref": ref,
            "policy_version": policy.policy_version,
            "current_tier": policy.current_tier.label,
            "charge": policy.current_tier.charge.model_dump(),
            "hours_until_check_in": policy.hours_until_check_in,
            "lcd": policy.lcd.isoformat(),
        },
        source=source,
        authority_rank=2,
        confidence=1.0,
    )
    if all(f.id != finding.id for f in state.findings):
        state.findings.append(finding)
    await persistence.upsert_finding(principal, finding, state.run_id)
    hooks.emit(state.session_id, FindingAddedEvent(data=finding))

    if state.budget.exceeded:
        state.route = "handoff"
        state.handoff_reason = "Run budget limit reached."
    else:
        state.route = "continue"
    return state
