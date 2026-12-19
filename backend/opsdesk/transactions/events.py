"""transactions event contracts (§10.2)."""

from typing import Literal

from pydantic import Field

from opsdesk.core.events import EventPayload, Handler


class OperationStateChanged(EventPayload):
    event_type = "transactions.operation.state_changed"
    operation_id: str
    booking_ref: str
    from_: str | None = Field(alias="from")
    to: str
    ticket_id: str | None = None
    session_id: str | None = None


class ConsentRecorded(EventPayload):
    event_type = "transactions.consent.recorded"
    operation_id: str
    consent_id: str
    decision: Literal["approved", "declined"]


class ApprovalRequested(EventPayload):
    event_type = "transactions.approval.requested"
    approval_id: str
    operation_id: str
    state: Literal["pending"]


class ApprovalDecided(EventPayload):
    event_type = "transactions.approval.decided"
    approval_id: str
    operation_id: str
    state: Literal["approved", "rejected"]


EVENTS: list[type[EventPayload]] = [OperationStateChanged, ConsentRecorded, ApprovalRequested, ApprovalDecided]
SUBSCRIPTIONS: list[tuple[str, Handler]] = []
