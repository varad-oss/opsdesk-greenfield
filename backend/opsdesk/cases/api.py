"""HTTP routes, mounted under /api/v1 (contract §9.1)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, ConfigDict, Field

from opsdesk.cases import intents as taxonomy
from opsdesk.cases import service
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
    IntentSuggestion,
    LinkedTicket,
    Rating,
    Reason,
    Ticket,
    TicketFilters,
    TicketMessage,
    TicketPatch,
    TicketStatus,
    TimelineEvent,
    ViewCount,
    WritableKind,
)
from opsdesk.core.deps import CurrentPrincipal, require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES
from opsdesk.core.pagination import Page, PageParams, paginate
from opsdesk.core.tenancy import STAFF_ROLES, Principal

router = APIRouter(tags=["cases"], responses=PROBLEM_RESPONSES)
Staff = Annotated[Principal, Depends(require_roles(*STAFF_ROLES))]
AgencyUser = Annotated[Principal, Depends(require_roles("agency_user"))]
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


class NewRating(_Input):
    score: int = Field(ge=1, le=5)
    comment: Reason | None = None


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
    filters = TicketFilters(**query.model_dump(include=set(TicketFilters.model_fields)))
    return await service.ticket_page(filters, query, query.sort)


@router.post("/tickets", status_code=201)
async def create_ticket(principal: Creator, body: CreateTicket, key: IdempotencyKey) -> Ticket:
    """The server sets who asked and how: an agency user always creates for themselves, through the portal."""
    if principal.role == "agency_user":
        mine = {"requester_id": principal.user_id, "created_via": "portal"}
        body = body.model_copy(update=mine)
    else:
        await service.check_requester(body.agency_id, body.requester_id)
        body = body.model_copy(update={"created_via": "ops"})
    return await service.create_ticket(body, key)


@router.get("/tickets/{ticket_id}")
async def get_ticket(_: CurrentPrincipal, ticket_id: str) -> Ticket:
    return await service.get_ticket(ticket_id)


@router.patch("/tickets/{ticket_id}")
async def update_ticket(_: CurrentPrincipal, ticket_id: str, body: TicketPatch) -> Ticket:
    return await service.update_ticket(ticket_id, body)


@router.post("/tickets/{ticket_id}/status")
async def change_status(_: Staff, ticket_id: str, body: StatusChange) -> Ticket:
    return await service.set_status(ticket_id, body.to, body.reason)


@router.post("/tickets/{ticket_id}/messages", status_code=201)
async def add_message(_: CurrentPrincipal, ticket_id: str, body: NewMessage, key: IdempotencyKey) -> TicketMessage:
    return await service.once(
        f"message:{ticket_id}",
        key,
        TicketMessage,
        lambda: service.add_message(ticket_id, body.kind, body.body, None, body.attachment_document_ids),
    )


@router.get("/tickets/{ticket_id}/messages")
async def list_messages(
    _: CurrentPrincipal, ticket_id: str, page: Annotated[PageParams, Query()]
) -> Page[TicketMessage]:
    return await service.messages(ticket_id, page)


@router.get("/tickets/{ticket_id}/timeline")
async def timeline(_: CurrentPrincipal, ticket_id: str, page: Annotated[PageParams, Query()]) -> Page[TimelineEvent]:
    return await service.timeline(ticket_id, page)


@router.get("/tickets/{ticket_id}/rating")
async def get_rating(_: CurrentPrincipal, ticket_id: str) -> Rating | None:
    """Null until the agency has rated the ticket."""
    return await service.rating(ticket_id)


@router.put("/tickets/{ticket_id}/rating")
async def rate(_: AgencyUser, ticket_id: str, body: NewRating) -> Rating:
    """For resolved and closed tickets. A second rating replaces the first."""
    return await service.rate(ticket_id, body.score, body.comment)


@router.get("/tickets/{ticket_id}/linked")
async def linked(_: CurrentPrincipal, ticket_id: str) -> list[LinkedTicket]:
    return await service.linked(ticket_id)


@router.post("/tickets/{ticket_id}/assign")
async def assign(_: Staff, ticket_id: str, body: Assignment) -> Ticket:
    await service.check_assignee(body.assignee_id)
    return await service.assign(ticket_id, body.assignee_id)


@router.post("/tickets/{ticket_id}/unassign")
async def unassign(_: Staff, ticket_id: str) -> Ticket:
    return await service.assign(ticket_id, None)


@router.post("/tickets/{ticket_id}/escalate", status_code=201)
async def escalate(_: Staff, ticket_id: str, body: NewEscalation, key: IdempotencyKey) -> Escalation:
    """Hands the ticket over: to the named person, or to whoever accepts it from the escalation queue."""
    await service.check_escalation_target(body.to_user_id)
    return await service.once(
        f"escalate:{ticket_id}",
        key,
        Escalation,
        lambda: service.escalate(ticket_id, body.reason, None, body.brief_id, body.to_user_id),
    )


@router.get("/escalations")
async def list_escalations(_: EscalationDesk, query: Annotated[EscalationQuery, Query()]) -> Page[EscalationItem]:
    return paginate(await service.escalations(query.state), query)


@router.post("/escalations/{escalation_id}/accept")
async def accept(_: EscalationDesk, escalation_id: str, body: EscalationNote | None = None) -> Escalation:
    return await service.move_escalation(escalation_id, "accepted", body.note if body else None)


@router.post("/escalations/{escalation_id}/resolve")
async def resolve(_: EscalationDesk, escalation_id: str, body: EscalationNote | None = None) -> Escalation:
    """Resolves the ticket too."""
    return await service.move_escalation(escalation_id, "resolved", body.note if body else None)


@router.post("/escalations/{escalation_id}/return")
async def return_to_desk(_: EscalationDesk, escalation_id: str, body: EscalationNote | None = None) -> Escalation:
    """Sends the ticket back to its desk, unassigned and open."""
    return await service.move_escalation(escalation_id, "returned", body.note if body else None)


FinishedToo = Annotated[
    bool, Query(description="Include resolved and closed tickets. Applies to all, region:{region} and intent:{code}.")
]


@router.get("/views")
async def view_counts(_: Staff, finished: FinishedToo = False) -> list[ViewCount]:
    """How many unfinished tickets each view of Browse holds: all, then region:{region} for every region, then
    intent:{code} for every type of request. The same tickets the views list, so each count is that view's length.
    With finished, resolved and closed tickets count too."""
    return await service.view_counts(finished=finished)


@router.get("/views/{view}")
async def view(
    _: Staff, view: str, page: Annotated[PageParams, Query()], finished: FinishedToo = False
) -> Page[Ticket]:
    """all, triage, mine, at_risk, escalations, region:{region}, intent:{code} or linked:{ticket_id}. Unfinished
    tickets only, except for linked, and for all, region and intent when finished is set. at_risk includes breached
    tickets, most urgent first. region:global is every region, the same tickets as all."""
    return await service.view(view, page, finished=finished)


@router.get("/intents")
async def intents(_: CurrentPrincipal) -> list[Intent]:
    return taxonomy.INTENTS


@router.post("/intents/suggest")
async def suggest(_: CurrentPrincipal, body: SuggestRequest) -> list[IntentSuggestion]:
    """The best three, most likely first."""
    return await taxonomy.suggest(body.text, body.booking_ref)
