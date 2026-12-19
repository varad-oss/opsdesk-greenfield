"""Tells people about changes to their tickets. Nobody is told of what they did themselves."""

from collections.abc import Iterable

from opsdesk.cases.schemas import Ticket
from opsdesk.core import tenancy
from opsdesk.core.events import EventEnvelope, Handler
from opsdesk.iam import public as iam
from opsdesk.platform.public import notify


async def _ticket(event: EventEnvelope) -> Ticket:
    from opsdesk.cases import service  # it publishes the events that are handled here

    return await service.get_ticket(event.data["ticket_id"])


async def _tell(event: EventEnvelope, ticket: Ticket, people: Iterable[str | None], type: str, text: str) -> None:
    for person in {p for p in people if p and p != event.actor.id}:
        section = "agency" if person == ticket.requester_id else "ops"
        data = {
            "title": f"{ticket.ticket_number} {text}",
            "body": ticket.title,
            "link": f"/{section}/tickets/{ticket.id}",
            "ticket_id": ticket.id,
        }
        await notify([person], type, data, event_id=event.id)


async def assigned(event: EventEnvelope) -> None:
    if event.data["assignee_id"]:
        ticket = await _ticket(event)
        await _tell(event, ticket, [event.data["assignee_id"]], "ticket.assigned", "is assigned to you")


async def escalated(event: EventEnvelope) -> None:
    ticket = await _ticket(event)
    managers = [event.data["to_user_id"]]
    if managers == [None]:
        # Only staff may list staff, and an event is handled as the ticket's agency.
        with tenancy.use(tenancy.Principal(role="ops_lead", display_name="OpsDesk")):
            managers = [user.id for user in await iam.list_staff(role="escalation_manager")]
    await _tell(event, ticket, managers, "ticket.escalated", "needs a manager")


async def replied(event: EventEnvelope) -> None:
    if event.data["kind"] != "public":
        return
    ticket = await _ticket(event)
    from_agency = event.actor.id == ticket.requester_id
    person = ticket.assignee_id if from_agency else ticket.requester_id
    await _tell(event, ticket, [person], "ticket.reply", "has a new reply")


async def resolved(event: EventEnvelope) -> None:
    if event.data["to"] == "resolved":
        ticket = await _ticket(event)
        await _tell(event, ticket, [ticket.requester_id], "ticket.resolved", "is resolved")


async def at_risk(event: EventEnvelope) -> None:
    ticket = await _ticket(event)
    await _tell(event, ticket, [ticket.assignee_id], "ticket.at_risk", "is at risk of missing its deadline")


async def breached(event: EventEnvelope) -> None:
    ticket = await _ticket(event)
    await _tell(event, ticket, [ticket.assignee_id], "ticket.breached", "has missed its deadline")


async def supplier_replied(event: EventEnvelope) -> None:
    if event.data["author_kind"] == "supplier":
        ticket = await _ticket(event)
        await _tell(event, ticket, [ticket.assignee_id], "ticket.supplier_reply", "has a reply from the supplier")


SUBSCRIPTIONS: list[tuple[str, Handler]] = [
    ("cases.ticket.assigned", assigned),
    ("cases.ticket.escalated", escalated),
    ("cases.message.added", replied),
    ("cases.ticket.status_changed", resolved),
    ("sla.ticket.at_risk", at_risk),
    ("sla.ticket.breached", breached),
    ("supply.side_message.added", supplier_replied),
]
