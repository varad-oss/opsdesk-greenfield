"""Investigate stage: run parallel read-only specialist investigators in DAG waves with caps and conflict detection."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from typing import Any

from opsdesk.agent import adapters, handoff_composer, investigators, persistence
from opsdesk.agent.casefile import CaseFile, IssueContext, PlanStep
from opsdesk.agent.events import FindingAddedEvent, StageChangedData, StageChangedEvent, StepCompletedEvent
from opsdesk.agent.investigators import (
    INVESTIGATORS,
    InvestigatorName,
    InvestigatorRunResult,
    StepOutcome,
    detect_and_link_conflicts,
    investigator_for_step,
    run_investigator,
    synthesize_travel_condition_steps,
)
from opsdesk.agent.nodes import NodeHooks, deterministic_id
from opsdesk.agent.schemas import AgentStep
from opsdesk.agent.standins import (
    KbSearchOutput,
    PolicyRuleSnapshot,
    tools_for_runtime,
)
from opsdesk.core.time import now


def _apply_data_to_state(state: CaseFile, step: PlanStep, data: Any) -> None:
    """Fold a read-only tool result into structured CaseFile caches."""
    issue_id = step.issue_id
    booking_ref = state.booking_ref_by_issue.get(issue_id, "")
    booking = state.bookings.get(booking_ref)

    policy = adapters.to_policy_output(data, booking_ref=booking_ref, booking=booking)
    if policy is not None:
        state.policies[policy.booking_ref] = policy
        return

    refunds = adapters.to_refunds_list(data)
    if refunds is not None:
        state.refund_results[issue_id] = {
            "booking_ref": booking_ref,
            "refunds": refunds,
        }
        return

    if isinstance(data, PolicyRuleSnapshot):
        state.policy_rules[data.code] = data.value
        return

    convs = adapters.to_side_conversations_list(data)
    if convs is not None:
        ctx = state.context.setdefault(issue_id, IssueContext())
        ctx.side_conversations = convs
        return

    reconf = adapters.to_reconfirm_dict(data, booking_ref=booking_ref, booking=booking)
    if reconf is not None:
        state.reconfirm_results[issue_id] = reconf
        return

    snap = adapters.to_booking_snapshot(data)
    if snap is not None:
        state.bookings[snap.ref] = snap
        return

    flight = adapters.to_flight_dict(data)
    if flight is not None:
        flight_key = f"{str(flight.get('carrier', '')).upper()} {flight.get('number', '')}"
        state.flight_statuses[flight_key] = flight
        return

    advisories = adapters.to_advisories_list(data)
    if advisories is not None:
        existing_ids = {a.get("id") for a in state.advisories}
        for adv in advisories:
            adv_id = adv.get("id")
            if adv_id not in existing_ids:
                state.advisories.append(adv)
                existing_ids.add(adv_id)
        return

    if isinstance(data, KbSearchOutput):
        state.kb_hits[issue_id] = [h.model_dump(mode="json") for h in data.hits]


async def _record_step(state: CaseFile, hooks: NodeHooks, step: AgentStep) -> None:
    principal = state.principal.to_principal()
    for idx, existing in enumerate(state.steps):
        if existing.id == step.id:
            state.steps[idx] = step
            break
    else:
        state.steps.append(step)
        state.step_counter += 1
    await persistence.upsert_step(principal, step)
    hooks.emit(state.session_id, StepCompletedEvent(data=step))


async def _merge_outcome(
    state: CaseFile,
    hooks: NodeHooks,
    outcome: StepOutcome,
) -> bool:
    """Apply one specialist step outcome to state & DB. Returns True if repeated-failure handoff triggered."""
    principal = state.principal.to_principal()
    step = outcome.step

    if outcome.agent_step is not None:
        await _record_step(state, hooks, outcome.agent_step)

    step.status = outcome.status
    if outcome.reason:
        step.reason = outcome.reason

    if outcome.status == "done" and outcome.data is not None:
        _apply_data_to_state(state, step, outcome.data)
        if outcome.finding is not None:
            if all(f.id != outcome.finding.id for f in state.findings):
                state.findings.append(outcome.finding)
            await persistence.upsert_finding(principal, outcome.finding, state.run_id)
            hooks.emit(state.session_id, FindingAddedEvent(data=outcome.finding))
        return False

    if outcome.status == "failed":
        err_code = outcome.error_code or "error"
        detail = outcome.reason or f"Tool {step.tool} failed."
        if err_code not in {"not_found", "validation_failed", "forbidden", "policy_violation", "timeout"}:
            failures = state.tool_failure_counts.get(step.tool, 0) + 1
            state.tool_failure_counts[step.tool] = failures
            if failures >= handoff_composer.REPEATED_TOOL_FAILURE_LIMIT:
                reason = (
                    f"Tool {step.tool} failed twice after retries ({detail}); handing off to an operations specialist."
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
                return True
        if not step.optional and step.issue_id not in state.handoff_reasons_by_issue:
            state.handoff_reasons_by_issue[step.issue_id] = detail

    return False


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    principal = state.principal.to_principal()
    state.stage = "investigate"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="investigate")))

    if await handoff_composer.check_wall_clock(state, hooks, stage="investigate"):
        return state

    # Synthesize optional travel_conditions steps (flight status & advisories) without altering playbooks.
    extra_steps = synthesize_travel_condition_steps(state)
    if extra_steps:
        state.plan.extend(extra_steps)

    tools = tools_for_runtime()
    step_by_id = {s.id: s for s in state.plan}
    intent_by_issue = {issue.id: issue.intent_code for issue in state.issues}
    calls_used_by_specialist: dict[tuple[str, InvestigatorName], int] = {}
    cap_reported_by_specialist: set[tuple[str, InvestigatorName]] = set()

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

        # Group ready steps by (issue_id, investigator) and dispatch all specialists concurrently.
        groups: OrderedDict[tuple[str, InvestigatorName], list[PlanStep]] = OrderedDict()
        for step in ready:
            inv_name = investigator_for_step(step, intent_by_issue.get(step.issue_id))
            step.investigator = inv_name
            groups.setdefault((step.issue_id, inv_name), []).append(step)

        coros = [
            run_investigator(
                INVESTIGATORS[inv_name],
                group_steps,
                issue_id=issue_id,
                booking_ref=state.booking_ref_by_issue.get(issue_id, ""),
                principal=principal,
                run_id=state.run_id,
                session_id=state.session_id,
                tools=tools,
                booking=state.bookings.get(state.booking_ref_by_issue.get(issue_id, "")),
                prior_calls=calls_used_by_specialist.get((issue_id, inv_name), 0),
                cap_already_reported=(issue_id, inv_name) in cap_reported_by_specialist,
                max_calls=investigators.MAX_TOOL_CALLS_PER_INVESTIGATOR,
                timeout_s=investigators.INVESTIGATOR_TIMEOUT_S,
            )
            for (issue_id, inv_name), group_steps in groups.items()
        ]
        wave_results: list[InvestigatorRunResult] = list(await asyncio.gather(*coros))

        # Deterministically merge wave outputs in dispatch order.
        for inv_result in wave_results:
            spec_key = (inv_result.issue_id, inv_result.investigator)
            calls_used_by_specialist[spec_key] = inv_result.calls_used
            if inv_result.cap_reached:
                cap_reported_by_specialist.add(spec_key)
            for outcome in inv_result.outcomes:
                if await _merge_outcome(state, hooks, outcome):
                    return state
            for guard_step in inv_result.guardrail_steps:
                await _record_step(state, hooks, guard_step)

    # Detect conflicts across findings on the same issue; never silently resolve them.
    prior_links = {f.id: list(f.conflicts_with or []) for f in state.findings}
    conflicts = detect_and_link_conflicts(state.findings)
    if conflicts:
        state.conflicts = [c.model_dump(mode="json") for c in conflicts]
        finding_by_id = {f.id: f for f in state.findings}
        for finding in state.findings:
            if list(finding.conflicts_with or []) != prior_links.get(finding.id, []):
                await persistence.upsert_finding(principal, finding, state.run_id)

        conflict_sources = []
        seen_source_refs: set[tuple[str, str]] = set()
        for conflict in conflicts:
            for fid in (conflict.winning_finding_id, conflict.conflicting_finding_id):
                fnd = finding_by_id.get(fid)
                if fnd is not None:
                    src_key = (fnd.source.kind, fnd.source.ref)
                    if src_key not in seen_source_refs:
                        seen_source_refs.add(src_key)
                        conflict_sources.append(fnd.source)

        decision_summary = "; ".join(c.summary for c in conflicts)
        decision_step = AgentStep(
            id=deterministic_id("stp", state.run_id, "investigate", "conflict_resolution"),
            run_id=state.run_id,
            stage="investigate",
            kind="decision",
            name="conflict_resolution",
            summary=decision_summary[:400],
            status="ok",
            latency_ms=0,
            sources=conflict_sources,
            at=now(),
        )
        await _record_step(state, hooks, decision_step)

    if state.budget.exceeded:
        await handoff_composer.trigger_budget_handoff(state, hooks, stage="investigate")
    else:
        state.route = "continue"
    return state
