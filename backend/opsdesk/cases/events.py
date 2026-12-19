"""Events this module emits, and the events it listens to (contract §10). Published from M2-04."""

from pydantic import ConfigDict, Field

from opsdesk.cases import notices
from opsdesk.cases.schemas import CreatedVia, MessageKind, TicketStatus
from opsdesk.core.events import EventEnvelope, EventPayload, Handler
from opsdesk.platform.public import enqueue_job
from opsdesk.sla.public import Priority


class TicketCreated(EventPayload):
    event_type = "cases.ticket.created"

    ticket_id: str
    ticket_number: str
    agency_id: str
    booking_ref: str | None = None
    intent_code: str | None = None
    priority: Priority
    created_via: CreatedVia


class TicketUpdated(EventPayload):
    event_type = "cases.ticket.updated"

    ticket_id: str
    changed: list[str]


class TicketStatusChanged(EventPayload):
    model_config = ConfigDict(extra="forbid", validate_by_name=True, validate_by_alias=True)
    event_type = "cases.ticket.status_changed"

    ticket_id: str
    from_: TicketStatus = Field(alias="from")
    to: TicketStatus


class TicketAssigned(EventPayload):
    event_type = "cases.ticket.assigned"

    ticket_id: str
    assignee_id: str | None = None
    queue: str
    routing_decision_id: str | None = None


class TicketEscalated(EventPayload):
    event_type = "cases.ticket.escalated"

    ticket_id: str
    escalation_id: str
    to_user_id: str | None = None


class MessageAdded(EventPayload):
    event_type = "cases.message.added"

    ticket_id: str
    message_id: str
    kind: MessageKind


EVENTS: list[type[EventPayload]] = [
    TicketCreated,
    TicketUpdated,
    TicketStatusChanged,
    TicketAssigned,
    TicketEscalated,
    MessageAdded,
]

FIND_DUPLICATES = "cases.find_duplicates"


async def look_for_duplicates(event: EventEnvelope) -> None:
    if event.type == TicketUpdated.event_type and not {"title", "description"} & set(event.data["changed"]):
        return
    payload = {"ticket_id": event.data["ticket_id"], "agency_id": event.agency_id}
    await enqueue_job(FIND_DUPLICATES, payload, idempotency_key=event.id)


SUBSCRIPTIONS: list[tuple[str, Handler]] = [
    (TicketCreated.event_type, look_for_duplicates),
    (TicketUpdated.event_type, look_for_duplicates),
    *notices.SUBSCRIPTIONS,
]
