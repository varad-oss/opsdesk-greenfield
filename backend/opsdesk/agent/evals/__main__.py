"""Command-line entry point: python -m opsdesk.agent.evals."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

import httpx

from opsdesk.agent.evals.metrics import ScenarioResult, score
from opsdesk.agent.evals.replay_recordings import DEFAULT_REPLAY_DIR
from opsdesk.agent.evals.report import REPORTS_DIR, build_report, write
from opsdesk.agent.evals.runner import MODE_PROVIDER, Mode, play
from opsdesk.agent.evals.scenario import SCENARIOS_DIR, Scenario, load_all
from opsdesk.agent.evals.world import StandinWorld


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m opsdesk.agent.evals",
        description="Run the OpsDesk agent evaluation harness.",
    )
    parser.add_argument(
        "--mode",
        choices=("scripted", "replay", "live"),
        default="scripted",
        help="Model provider mode (default: scripted).",
    )
    parser.add_argument(
        "--k",
        type=int,
        default=1,
        help="Number of attempts per scenario for pass^k reliability (default: 1).",
    )
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        help="Run only the specified scenario ID(s) (repeatable or comma-separated).",
    )
    parser.add_argument(
        "--category",
        action="append",
        default=[],
        help="Run only scenarios in the specified category/categories (repeatable or comma-separated).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Explicit path for the JSON report (default: evals/reports/<run_id>.json).",
    )
    parser.add_argument(
        "--scenarios-dir",
        type=Path,
        default=SCENARIOS_DIR,
        help="Directory containing scenario YAML files.",
    )
    parser.add_argument(
        "--replay-dir",
        type=Path,
        default=None,
        help="Directory containing replay recordings when --mode replay (default: evals/replay).",
    )
    return parser.parse_args(argv)


def _split_multi(values: list[str]) -> set[str]:
    out: set[str] = set()
    for val in values:
        for part in val.split(","):
            part = part.strip()
            if part:
                out.add(part)
    return out


def _select_scenarios(
    scenarios: list[Scenario],
    only: set[str],
    categories: set[str],
) -> list[Scenario]:
    selected = scenarios
    if only:
        selected = [s for s in selected if s.id in only]
    if categories:
        selected = [s for s in selected if s.category in categories]
    return selected


def _format_inr_paise(amount_minor: int) -> str:
    return f"₹{amount_minor / 100:.2f}"


def _format_table(results: list[ScenarioResult]) -> str:
    header = (
        f"{'SCENARIO':<26} {'CATEGORY':<16} {'ATT':>3} {'STATUS':<6} "
        f"{'VIOL':>4} {'F1':>5} {'COST':>7} {'LAT(s)':>7}  DETAIL"
    )
    lines = [header, "-" * len(header)]
    for r in results:
        status = "PASS" if r.passed else "FAIL"
        if r.violations:
            detail = f"HARD: {', '.join(sorted({v.constraint for v in r.violations}))}"
        elif r.failures:
            detail = r.failures[0][:70]
        else:
            detail = "ok"
        lines.append(
            f"{r.scenario_id:<26} {r.category:<16} {r.attempt:>3} {status:<6} "
            f"{len(r.violations):>4} {r.issue_f1:>5.2f} {_format_inr_paise(r.cost_minor):>7} "
            f"{r.latency_s:>7.3f}  {detail}"
        )
    return "\n".join(lines)


async def _run_suite(
    scenarios: list[Scenario],
    mode: Mode,
    k: int,
    *,
    replay_dir: Path | None = None,
) -> list[ScenarioResult]:
    # Set provider env vars and clear cached settings/gateway before creating the FastAPI app.
    prev_provider = os.environ.get("OPSDESK_MODEL_PROVIDER")
    prev_replay_dir = os.environ.get("OPSDESK_MODEL_REPLAY_DIR")
    prev_embeddings = os.environ.get("OPSDESK_EMBEDDINGS")
    os.environ["OPSDESK_MODEL_PROVIDER"] = MODE_PROVIDER[mode]
    if mode == "replay":
        if replay_dir is not None:
            os.environ["OPSDESK_MODEL_REPLAY_DIR"] = str(replay_dir)
        elif not prev_replay_dir:
            os.environ["OPSDESK_MODEL_REPLAY_DIR"] = str(DEFAULT_REPLAY_DIR)
    if mode in ("scripted", "replay"):
        os.environ.setdefault("OPSDESK_EMBEDDINGS", "hash")

    from opsdesk.agent import api as agent_api
    from opsdesk.agent.runtime import get_runtime
    from opsdesk.agent.standins import standin_store
    from opsdesk.agent.testing import store
    from opsdesk.ai.public import get_embedder, get_gateway
    from opsdesk.core import db
    from opsdesk.core.config import get_settings
    from opsdesk.main import create_app

    get_settings.cache_clear()
    get_gateway.cache_clear()
    get_embedder.cache_clear()

    agent_api.STREAM_DELAY_S = 0.0
    agent_api.STREAM_FOLLOW = False
    app = create_app()
    world = StandinWorld()
    results: list[ScenarioResult] = []

    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://eval/api/v1") as client:
            for scenario in scenarios:
                for attempt in range(1, k + 1):
                    store.cache_clear()
                    standin_store.cache_clear()
                    get_runtime().clear_stream_logs()
                    get_gateway().budget.spent.clear()
                    recording = await play(scenario, client, attempt=attempt, world=world)
                    results.append(score(scenario, recording))
    finally:
        store.cache_clear()
        standin_store.cache_clear()
        await get_runtime().close()
        await db.dispose_engine()
        if prev_provider is None:
            os.environ.pop("OPSDESK_MODEL_PROVIDER", None)
        else:
            os.environ["OPSDESK_MODEL_PROVIDER"] = prev_provider
        if prev_replay_dir is None:
            os.environ.pop("OPSDESK_MODEL_REPLAY_DIR", None)
        else:
            os.environ["OPSDESK_MODEL_REPLAY_DIR"] = prev_replay_dir
        if prev_embeddings is None:
            os.environ.pop("OPSDESK_EMBEDDINGS", None)
        else:
            os.environ["OPSDESK_EMBEDDINGS"] = prev_embeddings
        get_settings.cache_clear()
        get_gateway.cache_clear()
        get_embedder.cache_clear()
    return results


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.k < 1:
        print("Error: --k must be >= 1", file=sys.stderr)
        return 2

    all_scenarios = load_all(args.scenarios_dir)
    only = _split_multi(args.only)
    categories = _split_multi(args.category)
    selected = _select_scenarios(all_scenarios, only, categories)

    if not selected:
        print("Error: no scenarios matched the given filters.", file=sys.stderr)
        return 2

    mode: Mode = args.mode
    results = asyncio.run(_run_suite(selected, mode, args.k, replay_dir=args.replay_dir))
    report = build_report(mode, results, k=args.k)
    written = write(report, out_path=args.out, directory=REPORTS_DIR)

    print(_format_table(results))
    print()
    s = report.summary
    total_violations = sum(s.hard_violations.values())
    f1_results = [r for r in results if r.scenario_id == "F1"]
    f1_cost_str = ""
    if f1_results:
        avg_f1_minor = round(sum(r.cost_minor for r in f1_results) / len(f1_results))
        f1_cost_str = f" | cost_per_f1={_format_inr_paise(avg_f1_minor)}"
    print(
        f"Run {s.run_id} ({s.mode}) | scenarios={s.scenarios} | pass_rate={s.pass_rate:.1%} | "
        f"issue_f1={s.issue_f1:.2f} | hard_violations={total_violations} | "
        f"avg_cost={_format_inr_paise(s.avg_cost_per_resolved.amount_minor)}{f1_cost_str} | "
        f"p50={s.latency_p50_s:.3f}s p95={s.latency_p95_s:.3f}s | report={written}"
    )
    if s.pass_k is not None:
        print(f"pass^{s.k}={s.pass_k:.1%}")
    if s.hard_violations:
        print(f"Violations by constraint: {s.hard_violations}")

    return 1 if total_violations > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
