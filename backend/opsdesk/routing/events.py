"""Events this module emits, and the events it listens to (contract §10)."""

from opsdesk.cases import public as cases
from opsdesk.core.events import EventEnvelope, EventPayload, Handler
from opsdesk.routing.public import route


async def route_new_ticket(event: EventEnvelope) -> None:
    """Tickets raised by people. The assistant routes its own, once it knows what it could not finish."""
    if event.data["created_via"] not in ("portal", "ops"):
        return
    ticket = await cases.get_ticket(event.data["ticket_id"])
    if ticket.status == "new" and ticket.assignee_id is None:  # not routed before, nor taken by someone
        await route(ticket.id)


EVENTS: list[type[EventPayload]] = []
SUBSCRIPTIONS: list[tuple[str, Handler]] = [("cases.ticket.created", route_new_ticket)]
