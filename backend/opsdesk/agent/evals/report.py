"""JSON report builder, writer, and reader for agent evaluations."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field
from ulid import ULID

from opsdesk.agent.evals.metrics import (
    ScenarioResult,
    autonomous_resolution_rate,
    avg_cost_per_resolved,
    hard_violation_counts,
    mean_issue_f1,
    pass_at_k,
    pass_rate,
    percentile,
    stage_latency_p50_ms,
)
from opsdesk.agent.evals.runner import Mode
from opsdesk.agent.schemas import EvalSummary
from opsdesk.core.time import now

REPORTS_DIR = Path(__file__).resolve().parents[4] / "evals" / "reports"


class EvalReport(BaseModel):
    """Full evaluation run report persisted as JSON."""

    summary: EvalSummary
    stage_latency_p50_ms: dict[str, float] = Field(default_factory=dict)
    autonomous_resolution_rate: float = 0.0
    results: list[ScenarioResult] = Field(default_factory=list)


def build_report(
    mode: Mode,
    results: list[ScenarioResult],
    *,
    k: int = 1,
    run_id: str | None = None,
) -> EvalReport:
    """Aggregate per-scenario results into an EvalReport."""
    resolved_id = run_id or f"evr_{ULID()}"
    unique_scenarios = len({r.scenario_id for r in results})
    latencies = [r.latency_s for r in results]

    summary = EvalSummary(
        run_id=resolved_id,
        mode=mode,
        scenarios=unique_scenarios,
        pass_rate=pass_rate(results),
        pass_k=pass_at_k(results, k),
        k=k if k > 1 else None,
        hard_violations=hard_violation_counts(results),
        issue_f1=mean_issue_f1(results),
        avg_cost_per_resolved=avg_cost_per_resolved(results),
        latency_p50_s=percentile(latencies, 50.0),
        latency_p95_s=percentile(latencies, 95.0),
        created_at=now(),
    )
    return EvalReport(
        summary=summary,
        stage_latency_p50_ms=stage_latency_p50_ms(results),
        autonomous_resolution_rate=autonomous_resolution_rate(results),
        results=results,
    )


def write(
    report: EvalReport,
    out_path: Path | None = None,
    directory: Path | None = None,
) -> Path:
    """Write an EvalReport JSON file and update latest.json when writing to directory."""
    payload = report.model_dump_json(indent=2) + "\n"
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload, encoding="utf-8")
        return out_path

    target_dir = directory if directory is not None else REPORTS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{report.summary.run_id}.json"
    target.write_text(payload, encoding="utf-8")
    (target_dir / "latest.json").write_text(payload, encoding="utf-8")
    return target


def latest(directory: Path | None = None) -> EvalReport | None:
    """Read the most recent EvalReport from directory, or None if none exist."""
    target_dir = directory if directory is not None else REPORTS_DIR
    latest_file = target_dir / "latest.json"
    if latest_file.is_file():
        return EvalReport.model_validate_json(latest_file.read_text(encoding="utf-8"))
    if not target_dir.is_dir():
        return None
    candidates = sorted(target_dir.glob("evr_*.json"), reverse=True)
    if not candidates:
        return None
    return EvalReport.model_validate_json(candidates[0].read_text(encoding="utf-8"))
