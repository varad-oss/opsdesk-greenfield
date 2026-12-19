"""travel event contracts (§10.2)."""

from pydantic import Field

from opsdesk.core.events import EventPayload, Handler
from opsdesk.travel.schemas import RefundStatus


class RefundStatusChanged(EventPayload):
    event_type = "travel.refund.status_changed"
    refund_ref: str
    booking_ref: str
    from_: RefundStatus | None = Field(alias="from")
    to: RefundStatus


class DisruptionDetected(EventPayload):
    event_type = "travel.disruption.detected"
    disruption_id: str
    kind: str
    airports: list[str]
    affected_count: int


EVENTS: list[type[EventPayload]] = [RefundStatusChanged, DisruptionDetected]
SUBSCRIPTIONS: list[tuple[str, Handler]] = []
