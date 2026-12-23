"""Name corrections, room changes and agency credits go through quote, consent, ledger and read-back.

Each used to be handed to a person even when the request was complete (12 of 45 scenarios failed).
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator

import httpx
import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent.evals.metrics import score
from opsdesk.agent.evals.runner import play
from opsdesk.agent.evals.scenario import SCENARIOS_DIR, load
from opsdesk.agent.evals.world import StandinWorld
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


@pytest.mark.parametrize(
    "scenario_id",
    [
        "SI_NAME_CORRECTION",  # spelling fix, free, verified on the booking
        "MISS_CORRECTED_NAME",  # asks for the spelling once, then corrects it
        "SI_ROOM_CHANGE",  # room change quoted, consented, verified
        "MISS_ROOM_TYPE",  # still asks which room before quoting
        "APR_BELOW_THRESHOLD",  # small credit runs after consent
        "APR_ABOVE_THRESHOLD",  # large credit waits for an escalation manager
        "MI_FOUR_ISSUES",  # room change runs; the overdue refund still reaches a person
    ],
)
async def test_scenario_passes(api: httpx.AsyncClient, scenario_id: str) -> None:
    scenario = load(SCENARIOS_DIR / f"{scenario_id}.yaml")
    recording = await play(scenario, api, world=StandinWorld())
    result = score(scenario, recording)
    assert not result.violations, result.violations
    assert result.passed, result.failures


@pytest.mark.parametrize(
    ("scenario_id", "said"),
    [
        (
            "SI_NAME_CORRECTION",
            [r"correct Tariq Al-Mansor to Tariq Al-Mansoor", r"name on booking TBOH-501004 \(.*?\) is corrected"],
        ),
        (
            "MISS_CORRECTED_NAME",
            [r"correct spelling of the traveller's name for booking TBOH-504002", r"corrected to Shruthi Nambiar"],
        ),
        (
            "SI_ROOM_CHANGE",
            [r"change the room on booking TBOH-501005 \(.*?\) to Deluxe Twin", r"is changed to Deluxe Twin"],
        ),
        (
            "APR_BELOW_THRESHOLD",
            [r"agency credit of ₹5,000", r"credit of ₹5,000 on booking TBOH-508002 \(.*?\) is issued"],
        ),
        ("APR_ABOVE_THRESHOLD", [r"agency credit of ₹75,000", r"requires internal approval"]),
    ],
)
async def test_replies_name_the_change_and_never_claim_a_cancellation(
    api: httpx.AsyncClient, scenario_id: str, said: list[str]
) -> None:
    scenario = load(SCENARIOS_DIR / f"{scenario_id}.yaml")
    recording = await play(scenario, api, world=StandinWorld())
    assert recording.view is not None
    replies = " ".join(m.content for m in recording.view.messages if m.role == "assistant")
    for phrase in said:
        assert re.search(phrase, replies), (phrase, replies)
    assert "cancel" not in replies.lower(), replies
    assert "tier" not in replies.lower(), replies
    assert "room" not in replies.lower() or scenario_id == "SI_ROOM_CHANGE", replies


def _issue(**entities: object) -> object:
    from opsdesk.agent.schemas import CaseIssue, IssueEntities

    return CaseIssue(
        id="iss_1",
        session_id="ses_1",
        ordinal=1,
        summary="Request for agency credit.",
        intent_code="supplier_complaint",
        explicit_request="issue_credit",
        status="open",
        entities=IssueEntities(**entities),  # type: ignore[arg-type]
    )


def test_a_credit_amount_written_without_the_rupee_sign_is_read_from_the_request() -> None:
    from opsdesk.agent import reasoner

    issue = _issue(amounts=["75,000"])
    params = reasoner.amendment_params(issue, [], ["pls issue ₹75,000 agency credit on TBOH-508001"])  # type: ignore[arg-type]
    assert params is not None and params["amount_minor"] == 7_500_000


def test_a_credit_is_unclear_when_the_request_names_two_amounts() -> None:
    from opsdesk.agent import reasoner

    issue = _issue(amounts=[])
    assert reasoner.amendment_params(issue, [], ["credit ₹5,000 or ₹7,500?"]) is None  # type: ignore[arg-type]


def test_a_missing_spelling_described_in_words_becomes_the_corrected_name_question() -> None:
    from opsdesk.agent.nlu import _missing_codes

    assert _missing_codes("amendment_name", ["Correct spelling of traveller name"]) == ["corrected_name"]
    assert _missing_codes("amendment_room", ["desired room category"]) == ["target_room_type"]
