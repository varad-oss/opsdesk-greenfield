"""HTTP routes, mounted under /api/v1 (contract §9.1). I0 stubs on the in-memory store; M2-04 moves them to SQL."""

from typing import Annotated, Literal, get_args

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, ConfigDict, Field

from opsdesk.cases.intents import INTENTS, suggest_placeholder
from opsdesk.cases.schemas import (
    Body,
    BookingRef,
    CreateTicket,
    DocumentIds,
    Escalation,
    EscalationItem,
    EscalationState,
    Id,
    Intent,
    IntentCode,
    IntentSuggestion,
    LinkedTicket,
    Reason,
    Ticket,
    TicketFilters,
    TicketMessage,
    TicketPatch,
    TicketStatus,
    TimelineEvent,
    WritableKind,
)
from opsdesk.cases.testing import store
from opsdesk.core.deps import CurrentPrincipal, require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES, FieldError, ProblemError
from opsdesk.core.pagination import Page, PageParams, paginate
from opsdesk.core.tenancy import STAFF_ROLES, Principal, Region

router = APIRouter(tags=["cases"], responses=PROBLEM_RESPONSES)
Staff = Annotated[Principal, Depends(require_roles(*STAFF_ROLES))]
Creator = Annotated[Principal, Depends(require_roles("agency_user", *STAFF_ROLES))]
# Contract §5.3 lets admins work the escalation queue as well; the route table in §9.1 leaves them out.
EscalationDesk = Annotated[Principal, Depends(require_roles("escalation_manager", "ops_lead", "admin"))]
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=200)]
TicketSort = Literal["created_at", "-created_at", "updated_at", "-updated_at"]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TicketQuery(TicketFilters, PageParams):
    sort: TicketSort = "-created_at"


class EscalationQuery(PageParams):
    state: EscalationState | None = None


class StatusChange(_Input):
    to: TicketStatus
    reason: Reason | None = None


class NewMessage(_Input):
    kind: WritableKind
    body: Body
    attachment_document_ids: DocumentIds = []


class Assignment(_Input):
    assignee_id: Id


class NewEscalation(_Input):
    reason: Reason
    to_user_id: Id | None = None
    brief_id: Id | None = None


class EscalationNote(_Input):
    note: Reason | None = None


class SuggestRequest(_Input):
    text: str = Field(min_length=1, max_length=10_000)
    booking_ref: BookingRef | None = None


@router.get("/tickets")
async def list_tickets(_: CurrentPrincipal, query: Annotated[TicketQuery, Query()]) -> Page[Ticket]:
    names = set(TicketFilters.model_fields)
    tickets = await store().find_tickets(TicketFilters(**query.model_dump(include=names)))
    field = query.sort.removeprefix("-")
    tickets.sort(key=lambda t: (getattr(t, field), t.id), reverse=query.sort.startswith("-"))
    return paginate(tickets, query)


@router.post("/tickets", status_code=201)
async def create_ticket(principal: Creator, body: CreateTicket, key: IdempotencyKey) -> Ticket:
    """The server sets who asked and how: an agency user always creates for themselves, through the portal."""
    if principal.role == "agency_user":
        mine = {"requester_id": principal.user_id, "created_via": "portal"}
        body = body.model_copy(update=mine)
    else:
        body = body.model_copy(update={"created_via": "ops"})
    return await store().once("create", key, lambda: store().create_ticket(body))


@router.get("/tickets/{ticket_id}")
async def get_ticket(_: CurrentPrincipal, ticket_id: str) -> Ticket:
    return await store().get_ticket(ticket_id)


@router.patch("/tickets/{ticket_id}")
async def update_ticket(_: CurrentPrincipal, ticket_id: str, body: TicketPatch) -> Ticket:
    return await store().update_ticket(ticket_id, body)


@router.post("/tickets/{ticket_id}/status")
async def change_status(_: Staff, ticket_id: str, body: StatusChange) -> Ticket:
    return await store().set_status(ticket_id, body.to, body.reason)


@router.post("/tickets/{ticket_id}/messages", status_code=201)
async def add_message(_: CurrentPrincipal, ticket_id: str, body: NewMessage, key: IdempotencyKey) -> TicketMessage:
    return await store().once(
        f"message:{ticket_id}",
        key,
        lambda: store().add_message(ticket_id, body.kind, body.body, None, body.attachment_document_ids),
    )


@router.get("/tickets/{ticket_id}/messages")
async def list_messages(
    _: CurrentPrincipal, ticket_id: str, page: Annotated[PageParams, Query()]
) -> Page[TicketMessage]:
    return paginate(await store().list_messages(ticket_id), page)


@router.get("/tickets/{ticket_id}/timeline")
async def timeline(_: CurrentPrincipal, ticket_id: str, page: Annotated[PageParams, Query()]) -> Page[TimelineEvent]:
    return paginate(await store().list_timeline(ticket_id), page)


@router.get("/tickets/{ticket_id}/linked")
async def linked(_: CurrentPrincipal, ticket_id: str) -> list[LinkedTicket]:
    return await store().linked(ticket_id)


@router.post("/tickets/{ticket_id}/assign")
async def assign(_: Staff, ticket_id: str, body: Assignment) -> Ticket:
    return await store().assign(ticket_id, body.assignee_id)


@router.post("/tickets/{ticket_id}/unassign")
async def unassign(_: Staff, ticket_id: str) -> Ticket:
    return await store().assign(ticket_id, None)


@router.post("/tickets/{ticket_id}/escalate", status_code=201)
async def escalate(_: Staff, ticket_id: str, body: NewEscalation, key: IdempotencyKey) -> Escalation:
    return await store().once(
        f"escalate:{ticket_id}",
        key,
        lambda: store().escalate(ticket_id, body.reason, None, body.brief_id, body.to_user_id),
    )


@router.get("/escalations")
async def list_escalations(_: EscalationDesk, query: Annotated[EscalationQuery, Query()]) -> Page[EscalationItem]:
    return paginate(await store().list_escalations(query.state), query)


@router.post("/escalations/{escalation_id}/accept")
async def accept(_: EscalationDesk, escalation_id: str, body: EscalationNote | None = None) -> Escalation:
    return await store().move_escalation(escalation_id, "accepted", body.note if body else None)


@router.post("/escalations/{escalation_id}/resolve")
async def resolve(_: EscalationDesk, escalation_id: str, body: EscalationNote | None = None) -> Escalation:
    """Resolves the ticket too."""
    return await store().move_escalation(escalation_id, "resolved", body.note if body else None)


@router.post("/escalations/{escalation_id}/return")
async def return_to_desk(_: EscalationDesk, escalation_id: str, body: EscalationNote | None = None) -> Escalation:
    """Sends the ticket back to its desk, unassigned and open."""
    return await store().move_escalation(escalation_id, "returned", body.note if body else None)


async def _view(view: str, principal: Principal) -> list[Ticket]:
    name, _, value = view.partition(":")
    if name == "linked" and value:
        return [entry.ticket for entry in await store().linked(value)]
    if name == "region" and value in get_args(Region):
        tickets = await store().find_tickets(TicketFilters.model_validate({"region": value}))
    elif name == "intent" and value in get_args(IntentCode):
        tickets = await store().find_tickets(TicketFilters.model_validate({"intent_code": value}))
    elif view == "mine":
        tickets = await store().find_tickets(TicketFilters(assignee_id=principal.user_id))
    elif view in ("triage", "at_risk", "escalations"):
        tickets = await store().find_tickets()
    else:
        raise ProblemError("validation_failed", errors=[FieldError(field="path.view", message="Unknown view")])
    tickets = [t for t in tickets if t.status not in ("resolved", "closed")]
    if view == "triage":
        tickets = [t for t in tickets if t.assignee_id is None and t.status != "escalated"]
    elif view == "at_risk":
        tickets = [t for t in tickets if t.sla.state in ("at_risk", "breached")]
        tickets.sort(key=lambda t: t.sla.minutes_remaining or 0)
    elif view == "escalations":
        tickets = [t for t in tickets if t.status == "escalated"]
    return tickets


@router.get("/views/{view}")
async def view(principal: Staff, view: str, page: Annotated[PageParams, Query()]) -> Page[Ticket]:
    """triage, mine, at_risk, escalations, region:{region}, intent:{code} or linked:{ticket_id}. Unfinished
    tickets only, except for linked. at_risk includes breached tickets, most urgent first."""
    return paginate(await _view(view, principal), page)


@router.get("/intents")
async def intents(_: CurrentPrincipal) -> list[Intent]:
    return INTENTS


@router.post("/intents/suggest")
async def suggest(_: CurrentPrincipal, body: SuggestRequest) -> list[IntentSuggestion]:
    return suggest_placeholder(body.text)
