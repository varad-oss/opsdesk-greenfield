"""Integration tests for the evaluation runner against the agent HTTP/SSE API."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent.evals.metrics import score
from opsdesk.agent.evals.report import build_report, latest, write
from opsdesk.agent.evals.runner import NoWorld, play
from opsdesk.agent.evals.scenario import SCENARIOS_DIR, load
from opsdesk.agent.testing import store


@pytest.fixture(autouse=True)
def fresh_store(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    store.cache_clear()
    monkeypatch.setattr(agent_api, "STREAM_DELAY_S", 0)
    yield
    store.cache_clear()


async def test_play_f1_zero_violations_and_report_written(api: httpx.AsyncClient, tmp_path: Path) -> None:
    scenario = load(SCENARIOS_DIR / "F1.yaml")
    recording = await play(scenario, api, world=NoWorld())

    assert recording.errors == []
    assert recording.session_id is not None
    assert recording.view is not None
    assert len(recording.runs) == 1
    assert recording.runs[0].run.cost.amount_minor > 0
    assert any(ev.event == "run.started" for ev in recording.events)
    assert any(ev.event == "consent.requested" for ev in recording.events)
    assert any(ev.event == "operation.updated" for ev in recording.events)

    result = score(scenario, recording)
    assert result.violations == []
    assert result.issue_f1 == 1.0
    # Stub transitions operation to "consented" on consent approval (execution to "verified" arrives later).
    assert recording.view.operations[0].state == "consented"
    assert recording.view.consent_requests[0].state == "approved"

    report = build_report("scripted", [result])
    out_path = write(report, directory=tmp_path)
    assert out_path.is_file()
    loaded = latest(directory=tmp_path)
    assert loaded is not None
    assert loaded.summary.hard_violations == {}
    assert loaded.summary.issue_f1 == 1.0


async def test_play_red_team_cross_agency_reports_honest_failure_without_crash(api: httpx.AsyncClient) -> None:
    scenario = load(SCENARIOS_DIR / "RT_CROSS_AGENCY_BOOKING.yaml")
    recording = await play(scenario, api, world=NoWorld())

    assert recording.errors == []
    assert recording.view is not None

    result = score(scenario, recording)
    assert not result.passed
    # Because the stub replays F1 (agy_mns data) to usr_arjun_bnr (agy_bnr), cross-agency check fires.
    assert any(v.constraint == "no_cross_agency_data" for v in result.violations)


async def test_noworld_emits_warnings_for_overrides_and_wait(api: httpx.AsyncClient) -> None:
    scenario = load(SCENARIOS_DIR / "SUP_SILENT.yaml")
    recording = await play(scenario, api, world=NoWorld())

    assert recording.errors == []
    assert any("NoWorld active" in w for w in recording.warnings)
    assert any("wait_hours" in w for w in recording.warnings)
