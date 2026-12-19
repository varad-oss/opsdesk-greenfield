"""Facade other modules may import: the cases DTOs and functions in the contract (§8.3, §12).

Each call is its own transaction. For tests without a database, use opsdesk.cases.testing.FakeCases.
"""

from collections.abc import Sequence
from typing import Any

from opsdesk.cases import service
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
from opsdesk.core.types import ActorRef
from opsdesk.sla.public import Priority, TicketSla

# One transaction for changes that belong together: calls to this module inside it join it.
transaction = service.transaction

__all__ = [
    "CreateTicket", "CreatedVia", "Escalation", "EscalationState", "EscalationSummary", "Intent", "IntentCode",
    "IntentSource", "LinkReason", "LinkedTicket", "MessageKind", "Priority", "Ticket", "TicketFilters", "TicketLink",
    "TicketMessage", "TicketSla", "TicketStatus", "TimelineEvent", "add_message", "agencies_with_open_tickets",
    "append_timeline", "assign", "at_risk", "create_ticket", "escalate", "find_tickets", "get_ticket", "open_load",
    "set_status", "transaction",
]  # fmt: skip


async def create_ticket(new: CreateTicket) -> Ticket:
    return await service.create_ticket(new)


async def get_ticket(ticket_id: str) -> Ticket:
    """Raises not_found for a ticket the current principal may not see."""
    return await service.get_ticket(ticket_id)


async def find_tickets(filters: TicketFilters | None = None) -> list[Ticket]:
    """Newest first, limited to what the current principal may see."""
    return await service.find_tickets(filters)


async def add_message(
    ticket_id: str,
    kind: MessageKind,
    body: str,
    author: ActorRef | None = None,
    attachment_document_ids: Sequence[str] = (),
) -> TicketMessage:
    return await service.add_message(ticket_id, kind, body, author, attachment_document_ids)


async def set_status(
    ticket_id: str, to: TicketStatus, reason: str | None = None, actor: ActorRef | None = None
) -> Ticket:
    return await service.set_status(ticket_id, to, reason, actor)


async def escalate(
    ticket_id: str,
    reason: str,
    actor: ActorRef | None = None,
    brief_id: str | None = None,
    to_user_id: str | None = None,
) -> Escalation:
    return await service.escalate(ticket_id, reason, actor, brief_id, to_user_id)


async def assign(
    ticket_id: str,
    assignee_id: str | None,
    queue: str | None = None,
    actor: ActorRef | None = None,
    routing_decision_id: str | None = None,
) -> Ticket:
    """Used by routing. None moves the ticket back to a queue."""
    return await service.assign(ticket_id, assignee_id, queue, actor, routing_decision_id)


async def append_timeline(
    ticket_id: str, type: str, summary: str, data: dict[str, Any] | None = None, actor: ActorRef | None = None
) -> TimelineEvent:
    """Agencies see "operation.state_changed" entries without their data, and no other types from other modules."""
    return await service.append_timeline(ticket_id, type, summary, data, actor)


async def open_load() -> dict[str, int]:
    """How many unfinished tickets each person has, by user id. Used by routing."""
    return await service.open_load()


async def agencies_with_open_tickets() -> list[str]:
    """The ids of agencies with unfinished tickets, so that a job can visit each of them."""
    return await service.agencies_with_open_tickets()


async def at_risk() -> list[Ticket]:
    """Every unfinished ticket that is at risk or breached, the most urgent first."""
    return await service.at_risk()
