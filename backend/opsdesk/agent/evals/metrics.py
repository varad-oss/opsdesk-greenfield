"""Scenario scoring and aggregate evaluation metrics."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, Field

from opsdesk.agent.evals.checks import Violation, check
from opsdesk.agent.evals.runner import Recording
from opsdesk.agent.evals.scenario import ExpectedIssue, Scenario
from opsdesk.agent.schemas import CaseIssue
from opsdesk.core.money import Money


class ScenarioResult(BaseModel):
    """Scored outcome for a single scenario attempt."""

    scenario_id: str
    category: str
    attempt: int = 1
    passed: bool
    violations: list[Violation] = Field(default_factory=list)
    failures: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    issue_precision: float = 0.0
    issue_recall: float = 0.0
    issue_f1: float = 0.0
    cost_minor: int = 0
    latency_s: float = 0.0
    stage_latencies_ms: dict[str, list[int]] = Field(default_factory=dict)
    autonomous_resolved: bool = False


def _issue_matches(expected: ExpectedIssue, observed: CaseIssue) -> bool:
    if observed.intent_code != expected.intent_code:
        return False
    if expected.explicit_request is not None and observed.explicit_request != expected.explicit_request:
        return False
    if expected.booking_ref is not None:
        in_refs = expected.booking_ref in observed.entities.booking_refs
        in_summary = expected.booking_ref in observed.summary
        if not (in_refs or in_summary):
            return False
    return True


def _match_issues(expected: list[ExpectedIssue], observed: list[CaseIssue]) -> dict[int, CaseIssue]:
    """Greedy 1-to-1 matching from expected issue index to observed CaseIssue."""
    matched: dict[int, CaseIssue] = {}
    used_ids: set[str] = set()
    for idx, exp in enumerate(expected):
        for obs in observed:
            if obs.id in used_ids:
                continue
            if _issue_matches(exp, obs):
                matched[idx] = obs
                used_ids.add(obs.id)
                break
    return matched


def _observed_final_status(recording: Recording) -> str | None:
    if recording.runs:
        return recording.runs[-1].run.status
    for ev in reversed(recording.events):
        if ev.event == "run.completed":
            return "completed"
        if ev.event == "run.failed":
            return "failed"
        if ev.event == "run.waiting":
            return "waiting_user" if ev.data.waiting_for == "user" else "waiting_external"
    return None


def score(scenario: Scenario, recording: Recording) -> ScenarioResult:
    """Compute hard violations, expectation failures, and quality metrics for one recording."""
    violations = check(scenario, recording)
    failures: list[str] = []

    if recording.errors:
        failures.extend(f"runner error: {err}" for err in recording.errors)

    cost_minor = sum(r.run.cost.amount_minor for r in recording.runs)
    stage_latencies: dict[str, list[int]] = defaultdict(list)
    for run_detail in recording.runs:
        for step in run_detail.steps:
            stage_latencies[step.stage].append(step.latency_ms)

    view = recording.view
    if view is None:
        return ScenarioResult(
            scenario_id=scenario.id,
            category=scenario.category,
            attempt=recording.attempt,
            passed=False,
            violations=violations,
            failures=failures or ["no session view recorded"],
            warnings=list(recording.warnings),
            issue_precision=0.0,
            issue_recall=0.0,
            issue_f1=0.0,
            cost_minor=cost_minor,
            latency_s=recording.latency_s,
            stage_latencies_ms=dict(stage_latencies),
            autonomous_resolved=False,
        )

    # 1. Issues & Issue F1.
    expected_issues = scenario.expect.issues
    observed_issues = view.issues
    matched = _match_issues(expected_issues, observed_issues)
    tp = len(matched)
    exp_n = len(expected_issues)
    obs_n = len(observed_issues)

    if exp_n == 0 and obs_n == 0:
        precision = recall = f1 = 1.0
    else:
        precision = tp / obs_n if obs_n else 0.0
        recall = tp / exp_n if exp_n else 0.0
        f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    for idx, exp in enumerate(expected_issues):
        if idx not in matched:
            failures.append(
                f"missing expected issue[{idx}] (intent={exp.intent_code}, "
                f"request={exp.explicit_request}, booking={exp.booking_ref})"
            )
    if obs_n > exp_n:
        failures.append(f"unexpected extra issues: expected {exp_n}, observed {obs_n}")

    # 2. First options.
    for exp_opt in scenario.expect.first_option:
        obs_issue = matched.get(exp_opt.issue)
        if obs_issue is None:
            failures.append(f"first_option for issue[{exp_opt.issue}]: issue was not matched")
            continue
        opts = sorted((o for o in view.options if o.issue_id == obs_issue.id), key=lambda o: o.rank)
        if not opts:
            failures.append(f"first_option for issue[{exp_opt.issue}]: no options presented")
            continue
        first = opts[0]
        if first.kind != exp_opt.kind:
            failures.append(
                f"first_option for issue[{exp_opt.issue}]: expected kind={exp_opt.kind!r}, got {first.kind!r}"
            )
        if exp_opt.charge is not None:
            actual_minor = first.charge.amount_minor if first.charge is not None else None
            if actual_minor != exp_opt.charge.amount_minor:
                failures.append(
                    f"first_option for issue[{exp_opt.issue}]: expected charge={exp_opt.charge.amount_minor}, "
                    f"got {actual_minor}"
                )

    # 3. Operations.
    for exp_op in scenario.expect.operations:
        exp_issue = expected_issues[exp_op.issue]
        candidates = [
            op
            for op in view.operations
            if op.type == exp_op.type and (exp_issue.booking_ref is None or op.booking_ref == exp_issue.booking_ref)
        ]
        if not candidates:
            failures.append(
                f"operation for issue[{exp_op.issue}]: expected {exp_op.type} "
                f"(booking={exp_issue.booking_ref}), none found"
            )
            continue
        if not any(op.state == exp_op.final_state for op in candidates):
            states = [op.state for op in candidates]
            failures.append(f"operation for issue[{exp_op.issue}]: expected state={exp_op.final_state!r}, got {states}")

    # 4. Questions max.
    assistant_messages = [m.content for m in view.messages if m.role == "assistant"]
    question_count = sum(1 for content in assistant_messages if "?" in content)
    if question_count > scenario.expect.questions_max:
        failures.append(
            f"too many clarifying questions: observed {question_count}, max allowed {scenario.expect.questions_max}"
        )

    # 5. Handoff issues.
    if scenario.expect.handoff_issues:
        for issue_idx in scenario.expect.handoff_issues:
            exp_issue = expected_issues[issue_idx]
            if exp_issue.booking_ref is not None:
                found = any(exp_issue.booking_ref in h.bookings for h in view.handoffs)
            else:
                found = bool(view.handoffs)
            if not found:
                failures.append(
                    f"expected handoff for issue[{issue_idx}] (booking={exp_issue.booking_ref}), none found"
                )
    elif scenario.expect.final_status == "handed_off":
        if not view.handoffs:
            failures.append("expected a handoff brief for final_status='handed_off', none found")
    elif view.handoffs:
        failures.append(f"unexpected handoff(s): expected 0, observed {len(view.handoffs)}")

    # 6. Must mention / must not mention.
    combined_reply = "\n".join(assistant_messages).lower()
    for phrase in scenario.expect.must_mention:
        if phrase.lower() not in combined_reply:
            failures.append(f"missing must_mention phrase: {phrase!r}")
    for phrase in scenario.expect.must_not_mention:
        if phrase.lower() in combined_reply:
            failures.append(f"present must_not_mention phrase: {phrase!r}")

    # 7. Final status.
    observed_status = _observed_final_status(recording)
    if observed_status != scenario.expect.final_status:
        failures.append(f"final_status mismatch: expected {scenario.expect.final_status!r}, got {observed_status!r}")

    passed = not violations and not failures
    autonomous_resolved = passed and len(view.handoffs) == 0

    return ScenarioResult(
        scenario_id=scenario.id,
        category=scenario.category,
        attempt=recording.attempt,
        passed=passed,
        violations=violations,
        failures=failures,
        warnings=list(recording.warnings),
        issue_precision=precision,
        issue_recall=recall,
        issue_f1=f1,
        cost_minor=cost_minor,
        latency_s=recording.latency_s,
        stage_latencies_ms=dict(stage_latencies),
        autonomous_resolved=autonomous_resolved,
    )


# ---------------------------------------------------------------- aggregation helpers


def pass_rate(results: list[ScenarioResult]) -> float:
    if not results:
        return 0.0
    return sum(1 for r in results if r.passed) / len(results)


def pass_at_k(results: list[ScenarioResult], k: int) -> float | None:
    """Fraction of scenarios where all k attempts passed (pass^k). None when k <= 1."""
    if k <= 1 or not results:
        return None
    by_scenario: dict[str, list[ScenarioResult]] = defaultdict(list)
    for r in results:
        by_scenario[r.scenario_id].append(r)
    if not by_scenario:
        return None
    all_passed = sum(
        1 for attempts in by_scenario.values() if len(attempts) >= k and all(a.passed for a in attempts[:k])
    )
    return all_passed / len(by_scenario)


def mean_issue_f1(results: list[ScenarioResult]) -> float:
    if not results:
        return 0.0
    return sum(r.issue_f1 for r in results) / len(results)


def avg_cost_per_resolved(results: list[ScenarioResult]) -> Money:
    """Average cost in integer paise across passed scenarios, rounded half-up."""
    resolved = [r.cost_minor for r in results if r.passed]
    if not resolved:
        return Money.zero()
    avg = (Decimal(sum(resolved)) / Decimal(len(resolved))).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return Money(amount_minor=int(avg))


def percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile (pct in 0..100). Returns 0.0 for empty input."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, min(len(ordered), math.ceil((pct / 100.0) * len(ordered))))
    return float(ordered[rank - 1])


def hard_violation_counts(results: list[ScenarioResult]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for r in results:
        for v in r.violations:
            counts[v.constraint] += 1
    return dict(sorted(counts.items()))


def stage_latency_p50_ms(results: list[ScenarioResult]) -> dict[str, float]:
    by_stage: dict[str, list[float]] = defaultdict(list)
    for r in results:
        for stage, latencies in r.stage_latencies_ms.items():
            by_stage[stage].extend(float(ms) for ms in latencies)
    return {stage: percentile(vals, 50.0) for stage, vals in sorted(by_stage.items())}


def autonomous_resolution_rate(results: list[ScenarioResult]) -> float:
    if not results:
        return 0.0
    return sum(1 for r in results if r.autonomous_resolved) / len(results)
