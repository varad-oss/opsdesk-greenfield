"""Supply desk and supplier portal. The session determines supplier identity."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header

from opsdesk.core.deps import require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES
from opsdesk.core.tenancy import STAFF_ROLES
from opsdesk.supply import threads, waivers
from opsdesk.supply.schemas import (
    OpenConversation,
    ParticipantChange,
    ReconfirmResult,
    SideConversation,
    SideMessage,
    SideMessageInput,
    Supplier,
    WaiverDecision,
    WaiverInput,
    WaiverRequest,
)
from opsdesk.travel import public as travel

router = APIRouter(tags=["supply"], responses=PROBLEM_RESPONSES)
staff = [Depends(require_roles(*STAFF_ROLES))]
service = [Depends(require_roles(*STAFF_ROLES, "system"))]
portal = [Depends(require_roles("supplier"))]
shared = [Depends(require_roles(*STAFF_ROLES, "supplier"))]
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=200, pattern=r"\S")]


@router.get("/supply/suppliers", dependencies=staff)
async def suppliers() -> list[Supplier]:
    return await threads.suppliers()


@router.get("/supply/side-conversations", dependencies=staff)
async def conversations(ticket_id: str | None = None, booking_ref: str | None = None) -> list[SideConversation]:
    return await threads.list_side_conversations(ticket_id, booking_ref)


@router.post("/supply/side-conversations", dependencies=service)
async def open_conversation(body: OpenConversation, key: Key) -> SideConversation:
    return await threads.open_side_conversation(body)


@router.get("/supply/side-conversations/{id}/messages", dependencies=shared)
async def messages(id: str) -> list[SideMessage]:
    return await threads.messages(id)


@router.post("/supply/side-conversations/{id}/messages", dependencies=shared)
async def send_message(id: str, body: SideMessageInput, key: Key) -> SideMessage:
    return await threads.send_message(id, body)


@router.post("/supply/side-conversations/{id}/participants", dependencies=staff)
async def participants(id: str, body: ParticipantChange) -> SideConversation:
    return await threads.update_participants(id, body)


@router.post("/supply/waivers", dependencies=service)
async def request_waiver(body: WaiverInput, key: Key) -> WaiverRequest:
    return await waivers.request_waiver(body)


@router.get("/supply/waivers/{waiver_id}", dependencies=staff)
async def waiver(waiver_id: str) -> WaiverRequest:
    return await waivers.get_waiver(waiver_id)


@router.post("/supply/bookings/{booking_ref}/reconfirm", dependencies=service)
async def reconfirm(booking_ref: str) -> ReconfirmResult:
    return await waivers.reconfirm(booking_ref)


@router.get("/supplier-portal/inbox", dependencies=portal)
async def inbox() -> list[SideConversation]:
    return await threads.list_side_conversations()


@router.get("/supplier-portal/stays", dependencies=portal)
async def stays() -> list[travel.SupplierStay]:
    """Stays booked at the hotel's own property, from every agency, earliest check-in first. No prices."""
    return await travel.supplier_stays()


@router.post("/supplier-portal/waivers/{waiver_id}/decision", dependencies=portal)
async def decision(waiver_id: str, body: WaiverDecision) -> WaiverRequest:
    return await waivers.decide(waiver_id, body)
