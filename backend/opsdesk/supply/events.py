"""supply event contracts (§10.2)."""

from typing import Literal

from opsdesk.core.events import EventPayload, Handler


class SideMessageAdded(EventPayload):
    event_type = "supply.side_message.added"
    side_conversation_id: str
    ticket_id: str
    message_id: str
    author_kind: Literal["user", "ai_agent", "system", "supplier"]


class WaiverDecided(EventPayload):
    event_type = "supply.waiver.decided"
    waiver_id: str
    booking_ref: str
    outcome: Literal["approved", "declined", "info_requested"]
    ticket_id: str


EVENTS: list[type[EventPayload]] = [SideMessageAdded, WaiverDecided]
SUBSCRIPTIONS: list[tuple[str, Handler]] = []
