"""Facade other modules may import: the cases DTOs and functions in the contract (§8.3, §12).

I0 stub: the functions run on the in-memory FakeCases. M2-04 replaces their bodies, not their signatures.
"""

from collections.abc import Sequence
from typing import Any

from opsdesk.cases.schemas import (
    CreatedVia,
    CreateTicket,
    Escalation,
    EscalationState,
    EscalationSummary,
    Intent,
    IntentCode,
    IntentSource,
    LinkedTicket,
    LinkReason,
    MessageKind,
    Ticket,
    TicketFilters,
    TicketLink,
    TicketMessage,
    TicketStatus,
    TimelineEvent,
)
from opsdesk.cases.testing import store
from opsdesk.core.types import ActorRef
from opsdesk.sla.public import Priority, TicketSla

__all__ = [
    "CreateTicket", "CreatedVia", "Escalation", "EscalationState", "EscalationSummary", "Intent", "IntentCode",
    "IntentSource", "LinkReason", "LinkedTicket", "MessageKind", "Priority", "Ticket", "TicketFilters", "TicketLink",
    "TicketMessage", "TicketSla", "TicketStatus", "TimelineEvent", "add_message", "append_timeline", "assign",
    "create_ticket", "escalate", "find_tickets", "get_ticket", "set_status",
]  # fmt: skip


async def create_ticket(new: CreateTicket) -> Ticket:
    return await store().create_ticket(new)


async def get_ticket(ticket_id: str) -> Ticket:
    """Raises not_found for a ticket the current principal may not see."""
    return await store().get_ticket(ticket_id)


async def find_tickets(filters: TicketFilters | None = None) -> list[Ticket]:
    """Newest first, limited to what the current principal may see."""
    return await store().find_tickets(filters)


async def add_message(
    ticket_id: str,
    kind: MessageKind,
    body: str,
    author: ActorRef | None = None,
    attachment_document_ids: Sequence[str] = (),
) -> TicketMessage:
    return await store().add_message(ticket_id, kind, body, author, attachment_document_ids)


async def set_status(
    ticket_id: str, to: TicketStatus, reason: str | None = None, actor: ActorRef | None = None
) -> Ticket:
    return await store().set_status(ticket_id, to, reason, actor)


async def escalate(
    ticket_id: str,
    reason: str,
    actor: ActorRef | None = None,
    brief_id: str | None = None,
    to_user_id: str | None = None,
) -> Escalation:
    return await store().escalate(ticket_id, reason, actor, brief_id, to_user_id)


async def assign(
    ticket_id: str,
    assignee_id: str | None,
    queue: str | None = None,
    actor: ActorRef | None = None,
    routing_decision_id: str | None = None,
) -> Ticket:
    """Used by routing. None moves the ticket back to a queue."""
    return await store().assign(ticket_id, assignee_id, queue, actor, routing_decision_id)


async def append_timeline(
    ticket_id: str, type: str, summary: str, data: dict[str, Any] | None = None, actor: ActorRef | None = None
) -> TimelineEvent:
    """Agencies see "operation.state_changed" entries without their data, and no other types from other modules."""
    return await store().append_timeline(ticket_id, type, summary, data, actor)
