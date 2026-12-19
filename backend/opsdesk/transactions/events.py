"""transactions event contracts (§10.2)."""

from datetime import timedelta
from typing import Literal

from pydantic import Field

from opsdesk.core.config import get_settings
from opsdesk.core.events import EventEnvelope, EventPayload, Handler
from opsdesk.platform import public as platform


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


async def enqueue_confirmation(event: EventEnvelope) -> None:
    if event.data.get("to") != "submitted":
        return
    operation_id = event.data["operation_id"]
    await platform.enqueue_job(
        "transactions.confirm",
        {"agency_id": event.agency_id, "operation_id": operation_id},
        run_at=event.time + timedelta(seconds=get_settings().booking_confirm_delay_s),
        idempotency_key=operation_id,
    )


EVENTS: list[type[EventPayload]] = [OperationStateChanged, ConsentRecorded, ApprovalRequested, ApprovalDecided]
SUBSCRIPTIONS: list[tuple[str, Handler]] = [(OperationStateChanged.event_type, enqueue_confirmation)]
