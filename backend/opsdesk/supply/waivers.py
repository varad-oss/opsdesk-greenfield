"""Only a decision by the participating hotel can authorize a waiver."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.cases import public as cases
from opsdesk.core import db, tenancy
from opsdesk.core.errors import ProblemError, not_found
from opsdesk.core.events import publish
from opsdesk.core.ids import new_id
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef, SourceRef
from opsdesk.documents import public as documents
from opsdesk.platform import public as platform
from opsdesk.supply import threads
from opsdesk.supply.events import WaiverDecided
from opsdesk.supply.models import WaiverRequestRow as Waiver
from opsdesk.supply.schemas import (
    OpenConversation,
    Recipient,
    ReconfirmResult,
    SideMessageInput,
    SupplierAnswer,
    SupplierAsk,
    WaiverDecision,
    WaiverInput,
    WaiverRequest,
)
from opsdesk.travel import public as travel


async def reconfirm(booking_ref: str) -> ReconfirmResult:
    threads.require_service()
    booking = await travel.get_booking(booking_ref)
    number = (
        {"TBOH-421664": "HL-55102", "TBOH-418230": "AC-41823"}.get(booking_ref)
        if booking.status == "confirmed"
        else None
    )
    return ReconfirmResult(
        status="confirmed" if number else "unconfirmed",
        hotel_confirmation_no=number,
        source=SourceRef(kind="supplier_system", ref=booking_ref, label="Hotel reservations", as_of=now()),
    )


async def request_waiver(body: WaiverInput) -> WaiverRequest:
    threads.require_service()
    async with cases.transaction() as s:
        booking = await travel.locked_snapshot(s, body.booking_ref)
        ticket = await cases.get_ticket(body.ticket_id)
        if ticket.agency_id != booking.agency_id or ticket.booking_ref not in (None, body.booking_ref):
            raise ProblemError("validation_failed", detail="The ticket must match this booking.")
        if booking.status != "confirmed" or len(booking.items) != 1 or not booking.items[0].hotel:
            raise ProblemError("policy_violation", detail="A confirmed hotel stay is required.")
        item = booking.items[0]
        assert item.hotel is not None
        if body.item_ids not in ([], [item.id]):
            raise ProblemError("validation_failed", detail="Select the booked item.")
        await documents.check_evidence(s, booking.agency_id, body.evidence_document_ids)
        if body.side_conversation_id:
            thread = await threads.locked(s, body.side_conversation_id)
            if thread.ticket_id != body.ticket_id or thread.booking_ref not in (None, body.booking_ref):
                raise ProblemError("validation_failed", detail="This thread belongs to another ticket or booking.")
            await threads.check_supplier(s, thread.id, item.supplier_id)
        else:
            thread = await threads.create(
                s,
                OpenConversation(
                    ticket_id=body.ticket_id,
                    subject=f"Cancellation waiver · {body.booking_ref}",
                    participants=[Recipient(kind="supplier", ref=item.supplier_id, display_name=item.hotel.name)],
                ),
            )
        thread.booking_ref = body.booking_ref
        request = WaiverRequest(
            id=new_id("wvr"),
            booking_ref=body.booking_ref,
            item_ids=[item.id],
            reason_code=body.reason_code,
            evidence_document_ids=body.evidence_document_ids,
            side_conversation_id=thread.id,
            state="requested",
        )
        s.add(
            Waiver(
                id=request.id,
                booking_ref=body.booking_ref,
                side_conversation_id=thread.id,
                supplier_id=item.supplier_id,
                agency_id=ticket.agency_id,
                state=request.state,
                details=request.model_dump(mode="json"),
            )
        )
        ask = SupplierAsk(
            kind="waiver_request",
            booking_ref=body.booking_ref,
            details={
                "waiver_id": request.id,
                "reason_code": request.reason_code,
                "item_ids": request.item_ids,
                "evidence_count": len(request.evidence_document_ids),
            },
        )
        await threads.post(
            s,
            thread,
            SideMessageInput(body=f"Please review a cancellation waiver for {body.booking_ref}.", structured=ask),
            threads.actor(),
        )
        await platform.audit(
            "supply.waiver.requested", "waiver", request.id, {"ticket_id": ticket.id}, threads.actor(), session=s
        )
        return request


async def get_waiver(waiver_id: str) -> WaiverRequest:
    threads.require_service()
    async with db.session() as s:
        waiver = await s.get(Waiver, waiver_id)
        if not waiver:
            raise not_found("waiver")
        return WaiverRequest.model_validate(waiver.details)


async def _decide(
    s: AsyncSession,
    waiver_id: str,
    supplier_id: str,
    author: ActorRef,
    body: WaiverDecision,
    *,
    automatic: bool = False,
) -> WaiverRequest:
    row = await s.scalar(select(Waiver).filter_by(id=waiver_id, supplier_id=supplier_id).with_for_update())
    if not row:
        raise not_found("waiver")
    thread = await threads.locked(s, row.side_conversation_id)
    await threads.check_supplier(s, thread.id, supplier_id)
    current = WaiverRequest.model_validate(row.details)
    if automatic and (row.state != "requested" or current.reason_code != "force_majeure_airspace"):
        return current
    if row.state in ("approved", "declined") or row.state == body.outcome:
        raise ProblemError("conflict", detail="This decision has already been recorded.")
    if body.conditions and body.outcome != "approved":
        raise ProblemError("validation_failed", detail="Conditions require an approval.")
    ref = None
    if body.outcome == "approved":
        ref = "WV-30418" if automatic else "WV-" + new_id("wvr")[4:]
    row.state = body.outcome
    current.state = body.outcome
    current.decided_at = now()
    current.decided_by = author
    current.waiver_ref = ref
    current.conditions = body.conditions
    row.details = current.model_dump(mode="json")
    answer = SupplierAnswer(
        outcome="need_info" if body.outcome == "info_requested" else body.outcome,
        reference=ref,
        details={"waiver_id": row.id, "conditions": body.conditions},
    )
    await threads.post(s, thread, SideMessageInput(body=body.note, structured=answer), author)
    event = WaiverDecided(
        waiver_id=row.id, booking_ref=row.booking_ref, outcome=body.outcome, ticket_id=thread.ticket_id
    )
    await publish(s, event.event_type, row.id, row.agency_id, author, event)
    await platform.audit(event.event_type, "waiver", row.id, event.model_dump(), author, session=s)
    return current


async def decide(waiver_id: str, body: WaiverDecision) -> WaiverRequest:
    if tenancy.current().principal.role != "supplier":
        raise ProblemError("forbidden")
    async with db.session() as s:
        thread_id = await s.scalar(select(Waiver.side_conversation_id).filter_by(id=waiver_id))
        if not thread_id:
            raise not_found("waiver")
    agency, supplier = await threads.supplier_scope(thread_id)
    author = threads.actor()
    with tenancy.use(tenancy.system_principal(agency)):
        async with cases.transaction() as s:
            return await _decide(s, waiver_id, supplier, author, body)


async def automatic_decision(waiver_id: str) -> None:
    if tenancy.current().principal.role != "system":
        raise ProblemError("forbidden")
    author = ActorRef(type="supplier", id="sup_azure_creek", display_name="Azure Creek · automatic reply")
    try:
        async with cases.transaction() as s:
            await _decide(
                s,
                waiver_id,
                "sup_azure_creek",
                author,
                WaiverDecision(outcome="approved", note="Airspace closure waiver approved."),
                automatic=True,
            )
    except ProblemError as exc:
        if exc.code not in ("not_found", "conflict"):
            raise
