"""Events this module emits, and the events it listens to (contract §10). Published from M2-11."""

from opsdesk.core.events import EventPayload, Handler
from opsdesk.core.time import UtcDatetime
from opsdesk.sla.public import DueReason


class TicketAtRisk(EventPayload):
    event_type = "sla.ticket.at_risk"

    ticket_id: str
    due_at: UtcDatetime
    minutes_remaining: int
    due_reason: DueReason


class TicketBreached(EventPayload):
    event_type = "sla.ticket.breached"

    ticket_id: str
    due_at: UtcDatetime


EVENTS: list[type[EventPayload]] = [TicketAtRisk, TicketBreached]
SUBSCRIPTIONS: list[tuple[str, Handler]] = []
