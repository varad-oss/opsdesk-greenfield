"""Facade other modules may import: SLA policies and the due-time rules of contract §13."""

from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel

from opsdesk.core.time import UtcDatetime, now

Priority = Literal["p1", "p2", "p3", "p4"]
DueReason = Literal["priority", "lcd", "check_in"]
SlaState = Literal["ok", "at_risk", "breached", "met", "paused"]

CHECK_IN_INTENTS = frozenset(
    {"cancellation", "cancellation_waiver", "amendment_dates", "amendment_name", "amendment_room"}
)


class SlaPolicy(BaseModel):
    code: str
    priority: Priority
    first_response_minutes: int
    resolution_minutes: int
    lcd_buffer_minutes: int = 120
    check_in_buffer_minutes: int = 360
    pausable_in_pending: bool


class TicketSla(BaseModel):
    policy_code: str
    first_response_due_at: UtcDatetime | None = None
    resolution_due_at: UtcDatetime | None = None
    due_reason: DueReason
    state: SlaState
    minutes_remaining: int | None = None


# Resolution targets are in contract §13. First-response targets are ours: a quarter of them, at most 4 h.
POLICIES: dict[Priority, SlaPolicy] = {
    "p1": SlaPolicy(
        code="sla.p1", priority="p1", first_response_minutes=30, resolution_minutes=120, pausable_in_pending=False
    ),
    "p2": SlaPolicy(
        code="sla.p2", priority="p2", first_response_minutes=120, resolution_minutes=480, pausable_in_pending=False
    ),
    "p3": SlaPolicy(
        code="sla.p3", priority="p3", first_response_minutes=240, resolution_minutes=1440, pausable_in_pending=True
    ),
    "p4": SlaPolicy(
        code="sla.p4", priority="p4", first_response_minutes=240, resolution_minutes=4320, pausable_in_pending=True
    ),
}


def evaluate(
    *,
    created_at: datetime,
    priority: Priority,
    status: str,
    intent_code: str | None = None,
    lcd_at: datetime | None = None,
    check_in_at: datetime | None = None,
    resolved_at: datetime | None = None,
) -> TicketSla:
    """The earliest due time wins. A deadline that had already passed when the ticket was created is ignored."""
    policy = POLICIES[priority]
    due: list[tuple[datetime, DueReason]] = [(created_at + timedelta(minutes=policy.resolution_minutes), "priority")]
    if lcd_at and lcd_at > created_at:
        due.append((lcd_at - timedelta(minutes=policy.lcd_buffer_minutes), "lcd"))
    if check_in_at and check_in_at > created_at and intent_code in CHECK_IN_INTENTS:
        due.append((check_in_at - timedelta(minutes=policy.check_in_buffer_minutes), "check_in"))
    due_at, reason = min(due)

    remaining = due_at - now()
    state: SlaState
    if resolved_at is not None:
        state = "met" if resolved_at <= due_at else "breached"
    elif status == "pending" and policy.pausable_in_pending:
        state = "paused"
    elif remaining <= timedelta(0):
        state = "breached"
    elif remaining <= max((due_at - created_at) / 4, timedelta(minutes=60)):
        state = "at_risk"
    else:
        state = "ok"
    return TicketSla(
        policy_code=policy.code,
        first_response_due_at=created_at + timedelta(minutes=policy.first_response_minutes),
        resolution_due_at=due_at,
        due_reason=reason,
        state=state,
        minutes_remaining=int(remaining.total_seconds() // 60) if state in ("ok", "at_risk", "breached") else None,
    )
