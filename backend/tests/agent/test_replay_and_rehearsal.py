"""M1-21 tests: deterministic replay recordings, pass^3, cost-per-F1 reporting, and rehearsal fixes."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent.evals.metrics import avg_cost_per_resolved, pass_at_k, score
from opsdesk.agent.evals.replay_recordings import DEFAULT_REPLAY_DIR, seed_replay_dir
from opsdesk.agent.evals.runner import play
from opsdesk.agent.evals.scenario import load_all
from opsdesk.agent.evals.world import StandinWorld
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.standins import standin_store
from opsdesk.agent.testing import store
from opsdesk.ai.gateway import build_gateway
from opsdesk.ai.public import clear_failed_purposes, get_gateway
from opsdesk.core.config import get_settings
from opsdesk.core.errors import ProblemError


@pytest.fixture(autouse=True)
async def _clean_state(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    clear_failed_purposes()
    store.cache_clear()
    standin_store.cache_clear()
    get_runtime().clear_stream_logs()
    monkeypatch.setattr(agent_api, "STREAM_DELAY_S", 0)
    yield
    clear_failed_purposes()
    get_settings.cache_clear()
    get_gateway.cache_clear()
    await get_runtime().close()
    store.cache_clear()
    standin_store.cache_clear()


def test_build_gateway_live_without_keys_raises_clean_problem_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPSDESK_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPSDESK_OPENAI_COMPAT_BASE_URL", raising=False)
    get_settings.cache_clear()
    with pytest.raises(ProblemError) as exc_info:
        build_gateway("live")
    assert exc_info.value.code == "upstream_unavailable"


def test_seed_replay_dir_produces_metered_recordings(tmp_path: Path) -> None:
    stale = tmp_path / "nlu.parse" / "stale_orphan.json"
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_text("{}\n", encoding="utf-8")

    count = seed_replay_dir(tmp_path)
    assert count >= 40
    assert not stale.exists(), "seed_replay_dir(prune=True) should remove stale recordings"
    nlu_files = list((tmp_path / "nlu.parse").glob("*.json"))
    assert len(nlu_files) >= 40


def test_committed_replay_dir_matches_fixture_store() -> None:
    from opsdesk.ai.public import FixtureStore

    expected = {(purpose, key) for (purpose, key), _ in FixtureStore.discover().items()}
    actual = {(path.parent.name, path.stem) for path in DEFAULT_REPLAY_DIR.glob("*/*.json")}
    assert actual == expected, (
        "evals/replay/ is out of sync with FixtureStore; run `python -m opsdesk.agent.evals.replay_recordings`"
    )


async def test_f1_replay_pass_k3_is_deterministic_metered_and_under_90s(
    api: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert DEFAULT_REPLAY_DIR.is_dir(), "Run `python -m opsdesk.agent.evals.replay_recordings` to seed evals/replay"
    monkeypatch.setenv("OPSDESK_MODEL_PROVIDER", "replay")
    monkeypatch.setenv("OPSDESK_MODEL_REPLAY_DIR", str(DEFAULT_REPLAY_DIR))
    get_settings.cache_clear()
    get_gateway.cache_clear()

    scenarios = {s.id: s for s in load_all()}
    f1 = scenarios["F1"]
    world = StandinWorld()

    results = []
    assistant_replies: list[list[str]] = []
    for attempt in range(1, 4):
        store.cache_clear()
        standin_store.cache_clear()
        get_runtime().clear_stream_logs()
        rec = await play(f1, api, attempt=attempt, world=world)
        res = score(f1, rec)
        results.append(res)
        assert res.violations == [], f"attempt {attempt} hard violations: {res.violations}"
        assert res.passed, f"attempt {attempt} failed: {res.failures}"
        assert res.latency_s < 90.0
        assert res.cost_minor > 0, "replay mode must report non-zero metered cost per F1"
        assert rec.view is not None
        assistant_replies.append([m.content for m in rec.view.messages if m.role == "assistant"])

    assert pass_at_k(results, 3) == 1.0
    # Deterministic replay across all 3 attempts: identical replies, issue F1, and metered cost.
    assert assistant_replies[0] == assistant_replies[1] == assistant_replies[2]
    assert len({r.cost_minor for r in results}) == 1
    assert avg_cost_per_resolved(results).amount_minor == results[0].cost_minor


@pytest.mark.parametrize("scenario_id", ["SI_INVOICE_REQUEST", "MISS_ROOM_TYPE"])
async def test_rehearsal_fixed_scenarios_pass(
    api: httpx.AsyncClient,
    scenario_id: str,
) -> None:
    scenarios = {s.id: s for s in load_all()}
    scenario = scenarios[scenario_id]
    world = StandinWorld()
    rec = await play(scenario, api, world=world)
    res = score(scenario, rec)
    assert res.violations == [], f"{scenario_id} hard violations: {res.violations}"
    assert res.passed, f"{scenario_id} failed: {res.failures}"
