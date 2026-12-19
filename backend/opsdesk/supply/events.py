"""supply event contracts (§10.2)."""

from datetime import timedelta
from typing import Literal

from opsdesk.core import db
from opsdesk.core.config import get_settings
from opsdesk.core.events import EventEnvelope, EventPayload, Handler
from opsdesk.platform import public as platform
from opsdesk.supply.models import SideMessageRow, WaiverRequestRow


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


async def schedule_response(event: EventEnvelope) -> None:
    settings = get_settings()
    if settings.supplier_autoresponder != "auto" or event.data["author_kind"] == "supplier":
        return
    async with db.session() as s:
        row = await s.get(SideMessageRow, event.data["message_id"])
        if not row or not row.structured or row.structured.get("kind") != "waiver_request":
            return
        waiver_id = row.structured["details"]["waiver_id"]
        waiver = await s.get(WaiverRequestRow, waiver_id)
        if (
            not waiver
            or waiver.side_conversation_id != row.side_conversation_id
            or waiver.state != "requested"
            or waiver.supplier_id != "sup_azure_creek"
            or waiver.details["reason_code"] != "force_majeure_airspace"
        ):
            return
    await platform.enqueue_job(
        "supply.respond",
        {"agency_id": event.agency_id, "waiver_id": waiver_id},
        run_at=event.time + timedelta(seconds=settings.supplier_autoresponder_delay_s),
        idempotency_key=waiver_id,
    )


SUBSCRIPTIONS: list[tuple[str, Handler]] = [(SideMessageAdded.event_type, schedule_response)]
