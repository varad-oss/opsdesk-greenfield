"""Supplier DTOs for §8.7. Server-side timestamps and actors are authoritative."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from opsdesk.core.tenancy import Region
from opsdesk.core.time import UtcDatetime
from opsdesk.core.types import ActorRef, SourceRef

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
Reason = Literal["force_majeure_airspace", "flight_cancelled", "medical", "bereavement", "other"]
Outcome = Literal["approved", "declined", "info_requested"]


class SupplyBody(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)


class Supplier(SupplyBody):
    id: str
    name: str
    kind: Literal["hotel", "airline", "dmc"]
    region: Region
    portal_enabled: bool


class Recipient(SupplyBody):
    kind: Literal["supplier", "agency", "tbo_team", "email"]
    ref: Label
    display_name: Label
    added_at: UtcDatetime | None = None


class SideParticipant(Recipient):
    added_at: UtcDatetime


class SideConversation(SupplyBody):
    id: str
    ticket_id: str
    subject: str
    status: Literal["open", "awaiting_reply", "answered", "closed"]
    participants: list[SideParticipant]
    last_message_at: UtcDatetime | None = None
    created_by: ActorRef
    created_at: UtcDatetime


class SupplierAsk(SupplyBody):
    kind: Literal["waiver_request", "reconfirmation", "refund_chase", "availability", "info"]
    booking_ref: Label
    details: dict[str, Any] = Field(default_factory=dict)


class SupplierAnswer(SupplyBody):
    outcome: Literal["approved", "declined", "alternative_offered", "need_info", "confirmed"]
    reference: Label | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class SideMessageInput(SupplyBody):
    body: Text
    structured: SupplierAsk | SupplierAnswer | None = None


class SideMessage(SideMessageInput):
    id: str
    side_conversation_id: str
    author: ActorRef
    at: UtcDatetime


class OpenConversation(SupplyBody):
    ticket_id: Label
    subject: Label
    participants: list[Recipient] = Field(min_length=1, max_length=30)
    first_message: SideMessageInput | None = None


class ParticipantChange(SupplyBody):
    add: list[Recipient] = Field(default_factory=list, max_length=30)
    remove: list[Label] = Field(default_factory=list, max_length=30)


class WaiverInput(SupplyBody):
    booking_ref: Label
    item_ids: list[Label] = Field(default_factory=list)
    reason_code: Reason
    evidence_document_ids: list[Label] = Field(default_factory=list, max_length=20)
    side_conversation_id: Label | None = None
    ticket_id: Label


class WaiverRequest(SupplyBody):
    id: str
    waiver_ref: str | None = None
    booking_ref: str
    item_ids: list[str]
    reason_code: Reason
    evidence_document_ids: list[str]
    side_conversation_id: str
    state: Literal["requested", "approved", "declined", "info_requested"]
    decided_at: UtcDatetime | None = None
    decided_by: ActorRef | None = None
    conditions: str | None = None


class WaiverDecision(SupplyBody):
    outcome: Outcome
    note: Text
    conditions: Text | None = None


class ReconfirmResult(SupplyBody):
    status: Literal["confirmed", "unconfirmed"]
    hotel_confirmation_no: str | None = None
    source: SourceRef
