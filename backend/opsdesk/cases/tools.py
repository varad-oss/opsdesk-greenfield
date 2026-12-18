"""Agent tools (contract §11.2). Writes act once per ToolContext.idempotency_key."""

from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from opsdesk.cases import service
from opsdesk.cases.schemas import (
    Body,
    BookingRef,
    CreateTicket,
    DocumentIds,
    Escalation,
    Id,
    IntentCode,
    LinkedTicket,
    Reason,
    Tags,
    Ticket,
    TicketFilters,
    TicketMessage,
    TicketPatch,
    TicketStatus,
    Title,
    WritableKind,
)
from opsdesk.core.errors import ProblemError
from opsdesk.core.tenancy import STAFF_ROLES, Role
from opsdesk.core.time import UtcDatetime
from opsdesk.core.tools import SideEffect, ToolContext, ToolOutput, ToolSpec, guarded
from opsdesk.core.types import SourceRef
from opsdesk.routing.public import RoutingDecision, RoutingHints, route
from opsdesk.sla.public import Priority

ROLES: frozenset[Role] = STAFF_ROLES | {"agency_user"}


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TicketInput(_Input):
    ticket_id: str


class FindTickets(_Input):
    booking_ref: BookingRef | None = None
    intent_code: IntentCode | None = None
    status: TicketStatus | None = None
    since: UtcDatetime | None = Field(default=None, description="Only tickets updated at or after this time")
    limit: int = Field(default=20, ge=1, le=50)


class TicketList(BaseModel):
    items: list[Ticket]
    total: int


class LinkedTickets(BaseModel):
    items: list[LinkedTicket]


class NewTicket(_Input):
    """The agency and requester come from the signed-in user. Staff copilots must name them."""

    title: Title
    description: Body
    intent_code: IntentCode | None = None
    priority: Priority | None = None
    booking_ref: BookingRef | None = None
    booking_item_id: Id | None = None
    case_group_id: Id | None = None
    attachment_document_ids: DocumentIds = []
    tags: Tags = []
    agency_id: Id | None = None
    requester_id: Id | None = None


class UpdateTicket(TicketInput):
    status: TicketStatus | None = None
    reason: Reason | None = None
    priority: Priority | None = None
    intent_code: IntentCode | None = None
    tags: Tags | None = None


class AddMessage(TicketInput):
    kind: WritableKind
    body: Body
    attachment_document_ids: DocumentIds = []


class EscalateTicket(TicketInput):
    reason: Reason
    brief_id: Id | None = None
    to_user_id: Id | None = None


class RouteTicket(TicketInput):
    hints: RoutingHints | None = None


def _source(ticket: Ticket) -> SourceRef:
    return SourceRef(
        kind="opsdesk_ledger", ref=ticket.id, label=f"Ticket {ticket.ticket_number}", as_of=ticket.updated_at
    )


async def _find(_: ToolContext, data: FindTickets) -> ToolOutput[TicketList]:
    filters = TicketFilters(
        booking_ref=data.booking_ref, intent_code=data.intent_code, status=data.status, updated_since=data.since
    )
    found = await service.find_tickets(filters, data.limit)
    total = await service.count_tickets(filters)
    return ToolOutput(TicketList(items=found, total=total), f"{total} tickets found", [_source(t) for t in found])


async def _get(_: ToolContext, data: TicketInput) -> ToolOutput[Ticket]:
    ticket = await service.get_ticket(data.ticket_id)
    return ToolOutput(ticket, f"{ticket.ticket_number} is {ticket.status}", [_source(ticket)])


async def _linked(_: ToolContext, data: TicketInput) -> ToolOutput[LinkedTickets]:
    items = await service.linked(data.ticket_id)
    return ToolOutput(LinkedTickets(items=items), f"{len(items)} linked tickets", [_source(i.ticket) for i in items])


async def _create(ctx: ToolContext, data: NewTicket) -> ToolOutput[Ticket]:
    principal = ctx.principal
    if principal.role == "agency_user":
        owner = {"agency_id": principal.agency_id, "requester_id": principal.user_id}
    elif data.agency_id and data.requester_id:
        await service.check_requester(data.agency_id, data.requester_id)
        owner = {"agency_id": data.agency_id, "requester_id": data.requester_id}
    else:
        raise ProblemError("validation_failed", detail="Staff must give agency_id and requester_id.")
    fields = data.model_dump(exclude={"agency_id", "requester_id"}) | owner | {"created_via": "assistant"}
    if data.intent_code:
        fields["intent_source"] = "agent"
    new = CreateTicket.model_validate(fields)
    ticket = await service.create_ticket(new, ctx.idempotency_key)
    return ToolOutput(ticket, f"Created {ticket.ticket_number}", [_source(ticket)])


async def _update(ctx: ToolContext, data: UpdateTicket) -> ToolOutput[Ticket]:
    async def run() -> Ticket:
        async with service.transaction():  # both changes, or neither
            if data.status:
                await service.set_status(data.ticket_id, data.status, data.reason)
            patch = TicketPatch(priority=data.priority, intent_code=data.intent_code, tags=data.tags)
            return await service.update_ticket(data.ticket_id, patch)

    ticket = await service.once(f"update:{data.ticket_id}", ctx.idempotency_key, Ticket, run)
    return ToolOutput(ticket, f"Updated {ticket.ticket_number}", [_source(ticket)])


async def _message(ctx: ToolContext, data: AddMessage) -> ToolOutput[TicketMessage]:
    message = await service.once(
        f"message:{data.ticket_id}",
        ctx.idempotency_key,
        TicketMessage,
        lambda: service.add_message(data.ticket_id, data.kind, data.body, None, data.attachment_document_ids),
    )
    return ToolOutput(message, "Public reply sent" if data.kind == "public" else "Internal note added")


async def _escalate(ctx: ToolContext, data: EscalateTicket) -> ToolOutput[Escalation]:
    await service.check_escalation_target(data.to_user_id)
    escalation = await service.once(
        f"escalate:{data.ticket_id}",
        ctx.idempotency_key,
        Escalation,
        lambda: service.escalate(data.ticket_id, data.reason, None, data.brief_id, data.to_user_id),
    )
    return ToolOutput(escalation, "Escalated to an escalation manager")


async def _route(ctx: ToolContext, data: RouteTicket) -> ToolOutput[RoutingDecision]:
    decision = await service.once(
        f"route:{data.ticket_id}", ctx.idempotency_key, RoutingDecision, lambda: route(data.ticket_id, data.hints)
    )
    return ToolOutput(decision, decision.reason_text)


def _spec[I: BaseModel, T: BaseModel](
    name: str,
    description: str,
    input_model: type[I],
    output_model: type[T],
    side_effect: SideEffect,
    action: Callable[[ToolContext, Any], Awaitable[ToolOutput[T]]],
) -> ToolSpec:
    return ToolSpec(
        name=name,
        description=description,
        input_model=input_model,
        output_model=output_model,
        side_effect=side_effect,
        allowed_roles=ROLES,
        idempotent=True,
        source_kind="opsdesk_ledger",
        owner="M2",
        handler=guarded(ROLES, action),
    )


TOOLS: list[ToolSpec] = [
    _spec(
        "cases.find_tickets",
        "Find the agency's tickets by booking reference, intent, status or last change. Newest first.",
        FindTickets,
        TicketList,
        "read",
        _find,
    ),
    _spec(
        "cases.get_ticket",
        "One ticket, with its SLA, escalation and number of linked tickets.",
        TicketInput,
        Ticket,
        "read",
        _get,
    ),
    _spec(
        "cases.get_linked_tickets",
        "Tickets related to this one, and why: same booking, same message, or same intent.",
        TicketInput,
        LinkedTickets,
        "read",
        _linked,
    ),
    _spec(
        "cases.create_ticket",
        "Create one ticket for one issue. Use the same case_group_id for every issue in one message.",
        NewTicket,
        Ticket,
        "write",
        _create,
    ),
    _spec(
        "cases.update_ticket",
        "Change a ticket's status, priority, intent or tags. Escalating has its own tool.",
        UpdateTicket,
        Ticket,
        "write",
        _update,
    ),
    _spec(
        "cases.add_message",
        "Add a public reply the agency can read, or an internal note only TBO staff can read.",
        AddMessage,
        TicketMessage,
        "write",
        _message,
    ),
    _spec(
        "cases.escalate_ticket",
        "Hand a ticket to an escalation manager, with the reason and the hand-off brief.",
        EscalateTicket,
        Escalation,
        "write",
        _escalate,
    ),
    _spec(
        "cases.route_ticket",
        "Send a ticket to the right desk or person. The routing rules decide; hints only help.",
        RouteTicket,
        RoutingDecision,
        "write",
        _route,
    ),
]
