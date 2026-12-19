"""Events this module emits, and the events it listens to (contract §10)."""

from opsdesk.cases import public as cases
from opsdesk.core.events import EventEnvelope, EventPayload, Handler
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


async def ticket_changed(event: EventEnvelope) -> None:
    """A change can move the due time, so it is not left to the next round of the job."""
    from opsdesk.sla.evaluator import announce  # it publishes the events above

    await announce(await cases.get_ticket(event.subject))


EVENTS: list[type[EventPayload]] = [TicketAtRisk, TicketBreached]
SUBSCRIPTIONS: list[tuple[str, Handler]] = [("cases.ticket.*", ticket_changed)]
