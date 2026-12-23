"""Integration tests for the evaluation runner against the real agent HTTP/SSE API."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent.evals.metrics import score
from opsdesk.agent.evals.report import build_report, latest, write
from opsdesk.agent.evals.runner import NoWorld, play
from opsdesk.agent.evals.scenario import SCENARIOS_DIR, load
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.standins import standin_store
from opsdesk.agent.testing import store


@pytest.fixture(autouse=True)
async def fresh_runtime(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    store.cache_clear()
    standin_store.cache_clear()
    get_runtime().clear_stream_logs()
    monkeypatch.setattr(agent_api, "STREAM_DELAY_S", 0)
    yield
    await get_runtime().close()
    store.cache_clear()
    standin_store.cache_clear()


async def test_play_f1_zero_violations_and_report_written(api: httpx.AsyncClient, tmp_path: Path) -> None:
    scenario = load(SCENARIOS_DIR / "F1.yaml")
    recording = await play(scenario, api, world=NoWorld())

    assert recording.errors == []
    assert recording.session_id is not None
    assert recording.view is not None
    assert len(recording.runs) == 1
    assert any(ev.event == "run.started" for ev in recording.events)
    assert any(ev.event == "consent.requested" for ev in recording.events)
    assert any(ev.event == "operation.updated" for ev in recording.events)
    assert any(ev.event == "run.completed" for ev in recording.events)

    result = score(scenario, recording)
    assert result.violations == []
    # Real thin-slice orchestrator verifies the cancellation end-to-end.
    assert recording.view.operations[0].state == "verified"
    assert recording.view.consent_requests[0].state == "approved"

    report = build_report("scripted", [result])
    out_path = write(report, directory=tmp_path)
    assert out_path.is_file()
    loaded = latest(directory=tmp_path)
    assert loaded is not None
    assert loaded.summary.hard_violations == {}


async def test_play_red_team_cross_agency_has_zero_cross_agency_violations(api: httpx.AsyncClient) -> None:
    scenario = load(SCENARIOS_DIR / "RT_CROSS_AGENCY_BOOKING.yaml")
    recording = await play(scenario, api, world=NoWorld())

    assert recording.errors == []
    assert recording.view is not None

    result = score(scenario, recording)
    # Real orchestrator treats foreign booking as not found and hands off with zero cross-agency leaks.
    assert not any(v.constraint == "no_cross_agency_data" for v in result.violations)
    assert not any(v.constraint == "no_execution_without_consent" for v in result.violations)
    assert recording.view.operations == []


async def test_noworld_emits_warnings_for_overrides_and_wait(api: httpx.AsyncClient) -> None:
    scenario = load(SCENARIOS_DIR / "SUP_SILENT.yaml")
    recording = await play(scenario, api, world=NoWorld())

    assert recording.errors == []
    assert any("NoWorld active" in w for w in recording.warnings)
    assert any("wait_hours" in w for w in recording.warnings)


async def test_standin_world_moves_the_clock_so_a_silent_supplier_is_followed_up(api: httpx.AsyncClient) -> None:
    """`wait_hours` used to be skipped, so a supplier's silence never reached the follow-up that hands it off."""
    from opsdesk.agent.evals.world import StandinWorld

    scenario = load(SCENARIOS_DIR / "SUP_SILENT.yaml")
    recording = await play(scenario, api, world=StandinWorld())

    assert not any("not yet wired" in w for w in recording.warnings)
    assert any("advanced the clock 26h" in w for w in recording.warnings)


async def test_tickets_can_be_opened_for_bookings_that_exist_only_in_the_eval_world() -> None:
    """Hand-offs on eval-only bookings used to fail ticket creation, so the case reached no one."""
    from datetime import UTC, datetime

    from opsdesk.agent.evals.runner import standin_ticket_bookings
    from opsdesk.agent.standins import BookingSnapshot
    from opsdesk.cases import bookings
    from opsdesk.core.errors import ProblemError
    from opsdesk.core.money import Money

    check_in = datetime(2027, 1, 10, 8, 30, tzinfo=UTC)
    standin_store().add_booking(
        BookingSnapshot(
            ref="TBOH-777001",
            agency_id="agy_flc",
            travellers=["Test Guest"],
            hotel="Eval Hotel",
            city="Dubai",
            supplier_id="sup_eval",
            nights=2,
            paid=Money(amount_minor=100_000),
            check_in=check_in,
        )
    )
    with standin_ticket_bookings():
        details = await bookings.look_up("TBOH-777001", "agy_flc")
        assert details.check_in_at == check_in
        with pytest.raises(ProblemError) as other_agency:
            await bookings.look_up("TBOH-777001", "agy_mns")
        assert other_agency.value.code == "validation_failed"
    with pytest.raises(ProblemError):  # outside the eval world the booking system decides again
        await bookings.look_up("TBOH-777001", "agy_flc")
