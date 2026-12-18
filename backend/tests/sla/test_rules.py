"""Due times and states (contract §13), on a frozen clock."""

from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest

from opsdesk.core.testing import DEMO_PRINCIPALS, T0, auth_headers
from opsdesk.sla.public import TicketSla, evaluate

HOUR = timedelta(hours=1)


def sla(age: timedelta = timedelta(0), **changes: Any) -> TicketSla:
    return evaluate(**{"created_at": T0 - age, "priority": "p3", "status": "open"} | changes)


@pytest.mark.parametrize(("priority", "hours"), [("p1", 2), ("p2", 8), ("p3", 24), ("p4", 72)])
def test_priority_targets(frozen_clock: datetime, priority: str, hours: int) -> None:
    result = sla(priority=priority)
    assert (result.resolution_due_at, result.due_reason) == (T0 + hours * HOUR, "priority")
    assert (result.state, result.minutes_remaining) == ("ok", hours * 60)


def test_the_cancellation_deadline_pulls_the_due_time_forward(frozen_clock: datetime) -> None:
    result = sla(lcd_at=T0 + 10 * HOUR)
    assert (result.resolution_due_at, result.due_reason) == (T0 + 8 * HOUR, "lcd")


def test_a_deadline_already_past_at_creation_is_ignored(frozen_clock: datetime) -> None:
    assert sla(lcd_at=T0 - HOUR).due_reason == "priority"


def test_check_in_counts_only_for_amendments_and_cancellations(frozen_clock: datetime) -> None:
    check_in = T0 + 12 * HOUR
    assert sla(check_in_at=check_in, intent_code="refund_status").due_reason == "priority"
    result = sla(check_in_at=check_in, intent_code="amendment_dates")
    assert (result.resolution_due_at, result.due_reason) == (T0 + 6 * HOUR, "check_in")


@pytest.mark.parametrize(
    ("priority", "remaining_minutes", "state"),
    [("p1", 61, "ok"), ("p1", 60, "at_risk"), ("p3", 361, "ok"), ("p3", 360, "at_risk"), ("p3", 0, "breached")],
)
def test_at_risk_is_a_quarter_of_the_window_or_an_hour(
    frozen_clock: datetime, priority: str, remaining_minutes: int, state: str
) -> None:
    window = {"p1": 120, "p3": 1440}[priority]
    assert sla(timedelta(minutes=window - remaining_minutes), priority=priority).state == state


def test_resolving_fixes_the_result(frozen_clock: datetime) -> None:
    old = timedelta(days=9)
    assert sla(old, status="resolved", resolved_at=T0 - old + HOUR).state == "met"
    assert sla(old, status="resolved", resolved_at=T0 - HOUR).state == "breached"


def test_only_low_priorities_pause(frozen_clock: datetime) -> None:
    assert [sla(priority=p, status="pending").state for p in ("p2", "p3", "p4")] == ["ok", "paused", "paused"]


async def test_policies_are_listed_for_staff(api: httpx.AsyncClient) -> None:
    policies = (await api.get("/sla/policies", headers=auth_headers(DEMO_PRINCIPALS["anita"]))).json()
    assert [(p["priority"], p["resolution_minutes"]) for p in policies] == [
        ("p1", 120), ("p2", 480), ("p3", 1440), ("p4", 4320),
    ]  # fmt: skip
    assert (await api.get("/sla/policies", headers=auth_headers(DEMO_PRINCIPALS["priya_mns"]))).status_code == 403
