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


def test_seed_replay_dir_prunes_removed_purpose_directories(tmp_path: Path) -> None:
    removed_dir = tmp_path / "obsolete.purpose"
    removed_dir.mkdir(parents=True, exist_ok=True)
    stale_file = removed_dir / "old_key.json"
    stale_file.write_text("{}\n", encoding="utf-8")

    count = seed_replay_dir(tmp_path)
    assert count >= 40
    assert not stale_file.exists()
    assert not removed_dir.exists(), "seed_replay_dir(prune=True) should remove stale purpose directories"


def test_knowledge_adapters_handle_m3_policy_rule_and_kb_search_output() -> None:
    from datetime import date

    from pydantic import BaseModel

    from opsdesk.agent import adapters, investigators, reasoner
    from opsdesk.agent.casefile import CaseFile, PlanStep, PrincipalSnapshot
    from opsdesk.agent.nodes import investigate as investigate_node
    from opsdesk.core.time import now
    from opsdesk.core.types import SourceRef
    from opsdesk.knowledge.schemas import KbHit, PolicyRule

    class _M3SearchOutput(BaseModel):
        hits: list[KbHit]

    sla_rule = PolicyRule(
        id="pr_sla",
        code="refund.sla.days",
        version="v2",
        effective_from=date(2026, 1, 1),
        description="Supplier refunds settle within 7 days.",
        rule={"days": 7},
    )
    waiver_rule = PolicyRule(
        id="pr_waiver",
        code="waiver.force_majeure.airspace",
        version="v2",
        effective_from=date(2026, 1, 1),
        description="Airspace closure force majeure waiver.",
        rule={"evidence_required": True},
    )
    retention_rule = PolicyRule(
        id="pr_ret",
        code="retention.date_change.same_rate",
        version="v2",
        effective_from=date(2026, 1, 1),
        description="Same-rate date change retention.",
        rule={"enabled": True},
    )
    disabled_rule = PolicyRule(
        id="pr_off",
        code="retention.date_change.same_rate",
        version="v2",
        effective_from=date(2026, 1, 1),
        description="Disabled retention.",
        rule={"enabled": False},
    )

    sla_snap = adapters.to_policy_rule_snapshot(sla_rule)
    assert sla_snap is not None
    assert sla_snap.code == "refund.sla.days"
    assert sla_snap.value == 7
    assert sla_snap.version == "v2"

    waiver_snap = adapters.to_policy_rule_snapshot(waiver_rule)
    assert waiver_snap is not None
    assert waiver_snap.value["eligible"] is True
    assert waiver_snap.value["requires_evidence"] is True

    ret_snap = adapters.to_policy_rule_snapshot(retention_rule)
    assert ret_snap is not None
    assert ret_snap.value["eligible"] is True

    off_snap = adapters.to_policy_rule_snapshot(disabled_rule)
    assert off_snap is not None
    assert off_snap.value["eligible"] is False

    search_out = _M3SearchOutput(
        hits=[
            KbHit(
                chunk_id="chk_1",
                document_id="doc_1",
                title="Refund Policy",
                section="refund.sla.days",
                text="Refunds settle within 7 days.",
                score=0.91,
                version="v2",
                effective_from=date(2026, 1, 1),
                source=SourceRef(kind="policy_kb", ref="doc_1", label="Refund Policy", as_of=now()),
            )
        ]
    )
    hits = adapters.to_kb_hits_list(search_out)
    assert hits is not None and len(hits) == 1
    assert hits[0]["title"] == "Refund Policy"
    assert hits[0]["effective_from"] == "2026-01-01"

    # End-to-end check through investigators.build_finding_from_step & investigate._apply_data_to_state
    state = CaseFile(
        session_id="ses_test",
        run_id="run_test",
        principal=PrincipalSnapshot(user_id="usr_priya", role="agency_user", agency_id="agy_mns", display_name="Priya"),
    )
    step = PlanStep(
        id="pst_1",
        step_key="rule_check",
        issue_id="iss_1",
        playbook_id="pb_1",
        playbook_version="v1",
        tool="knowledge.get_policy_rule",
    )
    for raw in (sla_rule, waiver_rule, retention_rule, search_out):
        investigate_node._apply_data_to_state(state, step, raw)

    assert state.policy_rules["refund.sla.days"] == 7
    assert reasoner.waiver_rule_eligible(state) is True
    assert reasoner.retention_date_change_eligible(state) is True
    assert len(state.kb_hits["iss_1"]) == 1

    rule_finding = investigators.build_finding_from_step(
        run_id="run_test",
        step=step,
        booking_ref="TBOH-418230",
        data=sla_rule,
        sources=[],
        as_of=now(),
    )
    assert rule_finding is not None
    assert "refund.sla.days = 7" in rule_finding.claim

    kb_finding = investigators.build_finding_from_step(
        run_id="run_test",
        step=step,
        booking_ref="TBOH-418230",
        data=search_out,
        sources=[],
        as_of=now(),
    )
    assert kb_finding is not None
    assert "Refund Policy" in kb_finding.claim


async def test_eval_run_suite_restores_embeddings_env(monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    from opsdesk.agent.evals import __main__ as evals_main
    from opsdesk.ai.public import get_embedder

    try:
        monkeypatch.delenv("OPSDESK_EMBEDDINGS", raising=False)
        await evals_main._run_suite([], "scripted", 1)
        assert "OPSDESK_EMBEDDINGS" not in os.environ

        monkeypatch.setenv("OPSDESK_EMBEDDINGS", "fastembed")
        await evals_main._run_suite([], "scripted", 1)
        assert os.environ.get("OPSDESK_EMBEDDINGS") == "fastembed"
        assert get_embedder().name == "fastembed"
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
        get_gateway.cache_clear()
        get_embedder.cache_clear()


async def test_runtime_syncs_gateway_spend_into_casefile_checkpoint(
    api: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert DEFAULT_REPLAY_DIR.is_dir()
    monkeypatch.setenv("OPSDESK_MODEL_PROVIDER", "replay")
    monkeypatch.setenv("OPSDESK_MODEL_REPLAY_DIR", str(DEFAULT_REPLAY_DIR))
    get_settings.cache_clear()
    get_gateway.cache_clear()

    scenarios = {s.id: s for s in load_all()}
    world = StandinWorld()
    rec = await play(scenarios["SI_INVOICE_REQUEST"], api, world=world)
    assert rec.session_id

    runtime = get_runtime()
    await runtime.start()
    snapshot = await runtime._compiled.aget_state({"configurable": {"thread_id": rec.session_id}})
    values = snapshot.values
    budget = values["budget"] if isinstance(values, dict) else values.budget
    spent_minor = budget["spent_minor"] if isinstance(budget, dict) else budget.spent_minor
    assert spent_minor > 0, "checkpointed CaseFile.budget.spent_minor should mirror gateway spend"
