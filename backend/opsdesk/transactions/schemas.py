"""Contract §8.6. A quote is immutable, including its id and expiry."""

from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from opsdesk.core.errors import Problem
from opsdesk.core.money import Money
from opsdesk.core.time import UtcDatetime
from opsdesk.core.types import ActorRef

OperationType = Literal[
    "cancel_booking", "cancel_item", "change_dates", "change_room", "name_correction", "apply_waiver", "issue_credit"
]
OperationState = Literal[
    "proposed",
    "quoted",
    "awaiting_consent",
    "consented",
    "awaiting_approval",
    "approved",
    "executing",
    "submitted",
    "confirmed",
    "verified",
    "failed",
    "compensating",
    "compensated",
    "expired",
    "withdrawn",
]
Channel = Literal["assistant_card", "assistant_message", "ops_console"]
Decision = Literal["approved", "declined"]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QuoteInput(Body):
    operation_type: OperationType
    booking_ref: str = Field(min_length=1)
    item_ids: list[str] = Field(default_factory=list)
    params: dict[str, Any] = Field(default_factory=dict)


class Breakdown(Body):
    charge: Money
    refund: Money
    fees: Money
    waiver_applied: str | None = None


class Quote(QuoteInput):
    model_config = ConfigDict(frozen=True)
    id: str
    breakdown: Breakdown
    policy_version: str
    policy_tier_label: str
    conditions_text: str | None = None
    valid_until: UtcDatetime
    quote_hash: str
    created_at: UtcDatetime


class OpenInput(Body):
    quote_id: str
    ticket_id: str | None = Field(None, min_length=1)
    session_id: str | None = Field(None, min_length=1)


class HistoryEntry(BaseModel):
    state: OperationState
    at: UtcDatetime
    actor: ActorRef
    note: str | None = None


class Operation(BaseModel):
    id: str
    ticket_id: str | None = None
    session_id: str | None = None
    agency_id: str
    type: OperationType
    booking_ref: str
    state: OperationState
    quote: Quote
    consent_id: str | None = None
    approval_id: str | None = None
    external_ref: str | None = None
    refund_ref: str | None = None
    last_error: Problem | None = None
    attempts: int = 0
    created_by: ActorRef
    history: list[HistoryEntry] = Field(default_factory=list)


class LedgerCondition(Body):
    type: Literal["max_charge", "waiver_approved"]
    value: Money | str | None = None

    @model_validator(mode="after")
    def valid_value(self) -> Self:
        if self.type == "max_charge":
            if not isinstance(self.value, Money) or self.value.amount_minor < 0:
                raise ValueError("A maximum charge needs a non-negative amount.")
        elif self.value is not None and (not isinstance(self.value, str) or not self.value):
            raise ValueError("The waiver reference must be a string.")
        return self


ConsentCondition = LedgerCondition


class ConsentInput(Body):
    quote_hash: str
    decision: Decision
    conditions: list[LedgerCondition] = Field(default_factory=list)
    channel: Channel
    evidence_message_id: str | None = None


class Consent(ConsentInput):
    id: str
    operation_id: str
    actor: ActorRef
    recorded_at: UtcDatetime
    expires_at: UtcDatetime
    revoked_at: UtcDatetime | None = None


class ApprovalRequest(BaseModel):
    id: str
    operation_id: str
    reason: str
    required_role: Literal["escalation_manager", "ops_lead"] = "escalation_manager"
    state: Literal["pending", "approved", "rejected"] = "pending"
    decided_by: ActorRef | None = None
    decided_at: UtcDatetime | None = None


class ApprovalView(ApprovalRequest):
    operation: Operation


class ApprovalNote(Body):
    note: str = Field(min_length=1, max_length=1000, pattern=r"\S")
