"""Ticket DTOs (contract §8.3). Other modules import them from cases.public."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from opsdesk.core.ids import BOOKING_REF_PATTERN, ID_PATTERN, TICKET_NUMBER_PATTERN
from opsdesk.core.tenancy import Region
from opsdesk.core.time import UtcDatetime
from opsdesk.core.types import ActorRef
from opsdesk.sla.public import Priority, SlaState, TicketSla

TicketStatus = Literal["new", "open", "pending", "escalated", "resolved", "closed"]
IntentSource = Literal["manual", "suggested", "agent"]
CreatedVia = Literal["portal", "assistant", "ops", "system"]
MessageKind = Literal["public", "internal", "system"]
WritableKind = Literal["public", "internal"]
LinkReason = Literal["same_booking", "same_agency_intent", "duplicate", "case_group", "manual"]
EscalationState = Literal["open", "accepted", "resolved", "returned"]
IntentCode = Literal[
    "cancellation",
    "cancellation_waiver",
    "amendment_dates",
    "amendment_name",
    "amendment_room",
    "refund_status",
    "refund_dispute",
    "reconfirmation",
    "special_request",
    "special_assistance",
    "no_show",
    "overbooking_relocation",
    "payment_issue",
    "invoice_request",
    "disruption_flight",
    "disruption_advisory",
    "supplier_complaint",
    "other",
]
Id = Annotated[str, StringConstraints(pattern=ID_PATTERN)]
BookingRef = Annotated[str, StringConstraints(pattern=BOOKING_REF_PATTERN)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1_000)]
Tags = Annotated[list[Annotated[str, StringConstraints(min_length=1, max_length=40)]], Field(max_length=20)]
DocumentIds = Annotated[list[Id], Field(max_length=20)]


class EscalationSummary(BaseModel):
    escalation_id: str
    state: EscalationState
    to_user_id: str | None = None
    escalated_at: UtcDatetime


class Ticket(BaseModel):
    id: str
    ticket_number: str = Field(pattern=TICKET_NUMBER_PATTERN)
    agency_id: str
    requester_id: str
    title: str
    description: str
    intent_code: IntentCode | None = None
    intent_source: IntentSource | None = None
    intent_confidence: float | None = None
    priority: Priority
    status: TicketStatus
    booking_ref: str | None = None
    booking_item_id: str | None = None
    check_in_at: UtcDatetime | None = None
    lcd_at: UtcDatetime | None = None
    lcd_local: str | None = None
    hotel_timezone: str | None = None
    region: Region | None = None
    assignee_id: str | None = None
    queue: str
    case_group_id: str | None = None
    created_via: CreatedVia
    created_by: ActorRef
    sla: TicketSla
    escalation: EscalationSummary | None = None
    theme_ids: list[str]
    tags: list[str]
    linked_count: int
    created_at: UtcDatetime
    updated_at: UtcDatetime


class TicketMessage(BaseModel):
    id: str
    ticket_id: str
    kind: MessageKind
    author: ActorRef
    body: str
    attachment_document_ids: list[str]
    created_at: UtcDatetime


class TicketLink(BaseModel):
    ticket_id: str
    linked_ticket_id: str
    reason: LinkReason
    score: float
    created_at: UtcDatetime


class LinkedTicket(BaseModel):
    ticket: Ticket
    link: TicketLink


class TimelineEvent(BaseModel):
    id: str
    ticket_id: str
    type: str
    actor: ActorRef
    summary: str
    data: dict[str, Any]
    at: UtcDatetime


class Rating(BaseModel):
    """What the agency thought of how its ticket was handled."""

    ticket_id: str
    score: int = Field(ge=1, le=5)
    comment: str | None = None
    rated_at: UtcDatetime


class Escalation(BaseModel):
    id: str
    ticket_id: str
    from_user_id: str
    to_user_id: str | None = None
    reason: str
    state: EscalationState
    brief_id: str | None = None
    created_at: UtcDatetime


class EscalationItem(Escalation):
    ticket: Ticket


class Intent(BaseModel):
    code: IntentCode
    label: str
    description: str
    parent_code: str | None = None
    examples: list[str]
    active: bool


class IntentSuggestion(BaseModel):
    code: IntentCode
    confidence: float = Field(ge=0, le=1)
    rationale: str


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateTicket(_Input):
    agency_id: Id
    requester_id: Id
    title: Title
    description: Body
    intent_code: IntentCode | None = None
    intent_source: IntentSource | None = None
    priority: Priority | None = None
    booking_ref: BookingRef | None = None
    booking_item_id: Id | None = None
    case_group_id: Id | None = None
    created_via: CreatedVia
    attachment_document_ids: DocumentIds = []
    tags: Tags = []


class TicketPatch(_Input):
    """A field that is absent or null stays as it is."""

    title: Title | None = None
    description: Body | None = None
    priority: Priority | None = None
    intent_code: IntentCode | None = None
    tags: Tags | None = None


class OpenCounts(BaseModel):
    """Unfinished tickets by SLA state, and how many of them are in triage."""

    states: dict[SlaState, int]
    in_triage: int


class ViewCount(BaseModel):
    """How many unfinished tickets one view holds, for the staff's own scope."""

    view: str = Field(examples=["all", "region:middle_east", "intent:refund_status"])
    count: int


class ThemeActivity(BaseModel):
    """How often a theme came up in two periods of the same length."""

    theme_id: str
    tickets: int
    tickets_before: int
    latest_ticket_ids: list[str]


class TicketFilters(BaseModel):
    status: TicketStatus | None = None
    priority: Priority | None = None
    intent_code: IntentCode | None = None
    region: Region | None = None
    assignee_id: str | None = None
    booking_ref: str | None = None
    agency_id: str | None = None
    sla_state: SlaState | None = None
    q: str | None = Field(default=None, max_length=200)
    updated_since: UtcDatetime | None = None
    theme_id: str | None = None
