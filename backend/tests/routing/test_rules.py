"""Who gets a ticket, and the reason people read (M2-10). Pure rules: no database."""

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from opsdesk.routing.rules import Agent, Choice, choose

NOON = datetime(2026, 12, 18, 8, 0, tzinfo=UTC)  # 12:00 in Dubai
ANITA = Agent("usr_anita", "Anita", "middle_east", frozenset({"hotel_cancellation", "waivers"}), "online", 3)
OMAR = Agent("usr_omar", "Omar", "middle_east", frozenset(), "offline", 0)
MEI = Agent("usr_mei", "Mei", "southeast_asia", frozenset(), "online", 2)
KIRAN = Agent("usr_kiran", "Kiran", None, frozenset({"refunds"}), "online", 1)
TEAM = [OMAR, ANITA, MEI, KIRAN]


def pick(team: list[Agent] = TEAM, at: datetime = NOON, **ticket: Any) -> Choice:
    facts: dict[str, Any] = {"region": "middle_east", "priority": "p3", "intent_code": None, "skill": None} | ticket
    return choose(team, at, **facts)


def test_journey_b_goes_to_anita_because_omar_is_offline() -> None:
    choice = pick(priority="p1")
    assert (choice.assignee_id, choice.queue) == ("usr_anita", "desk:middle_east")
    assert choice.reason_text == "Middle East desk · P1 · Anita online · Omar offline · load 3"
    assert choice.factors.model_dump() == {
        "region": "middle_east",
        "priority": "p1",
        "availability": "online",
        "time_window": "open, 08:00 to 20:00 in Dubai",
        "skill": None,
        "load": 3,
    }


def test_a_matching_skill_comes_before_a_lighter_load() -> None:
    omar = replace(OMAR, presence="online")
    assert pick([omar, ANITA], intent_code="cancellation").assignee_id == "usr_anita"
    assert pick([omar, ANITA], intent_code="special_request").assignee_id == "usr_omar"
    choice = pick([omar, ANITA], skill="waivers")
    assert choice.assignee_id == "usr_anita"
    assert choice.factors.skill == "waivers"
    assert "skill waivers" in choice.reason_text


def test_equal_agents_are_chosen_by_load_then_always_the_same_way() -> None:
    omar = replace(OMAR, presence="online", load=3)
    assert pick([omar, ANITA]).assignee_id == pick([ANITA, omar]).assignee_id == "usr_anita"


def test_a_refund_stays_at_its_desk_while_someone_is_there() -> None:
    assert pick(region="southeast_asia", intent_code="refund_status").assignee_id == "usr_mei"


def test_without_the_desk_a_specialist_steps_in() -> None:
    team = [replace(MEI, presence="away"), KIRAN, ANITA]
    choice = pick(team, region="southeast_asia", intent_code="refund_status")
    assert (choice.assignee_id, choice.queue) == ("usr_kiran", "desk:southeast_asia")
    assert "Mei away" in choice.reason_text


def test_without_the_desk_only_p1_goes_to_another_region() -> None:
    team = [OMAR, MEI]
    waiting = pick(team)
    assert (waiting.assignee_id, waiting.queue) == (None, "desk:middle_east")
    assert waiting.factors.availability == "nobody_online"
    assert waiting.reason_text == "Middle East desk · P3 · nobody online · Omar offline"
    urgent = pick(team, priority="p1")
    assert urgent.assignee_id == "usr_mei"
    assert "from the Southeast Asia desk" in urgent.reason_text


def test_a_ticket_without_a_region_needs_a_specialist_or_waits_in_triage() -> None:
    assert pick(region=None, intent_code="invoice_request").assignee_id == "usr_kiran"
    choice = pick(region=None, intent_code="special_request")
    assert (choice.assignee_id, choice.queue) == (None, "triage")
    assert choice.reason_text == "Triage · P3 · no region or specialist to go by"


@pytest.mark.parametrize(("hour", "closed"), [(3, True), (4, False), (15, False), (16, True)])
def test_desk_hours_are_in_the_regions_own_time(hour: int, closed: bool) -> None:
    choice = pick(at=NOON.replace(hour=hour))
    assert choice.assignee_id == "usr_anita"  # whoever is online works, whatever the hour
    assert ("outside desk hours" in choice.reason_text) is closed
    assert choice.factors.time_window is not None
    assert choice.factors.time_window.startswith("closed" if closed else "open")
