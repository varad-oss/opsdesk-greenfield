"""Explicit thread membership. A ticket transfer never supplies a recipient."""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.cases import public as cases
from opsdesk.core import db, tenancy
from opsdesk.core.errors import ProblemError, not_found
from opsdesk.core.events import publish
from opsdesk.core.ids import new_id
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef
from opsdesk.platform import public as platform
from opsdesk.supply.events import SideMessageAdded
from opsdesk.supply.models import SideConversationRow as Thread
from opsdesk.supply.models import SideMessageRow as Message
from opsdesk.supply.models import SideParticipantRow as Party
from opsdesk.supply.models import SupplierRow
from opsdesk.supply.schemas import (
    OpenConversation,
    ParticipantChange,
    Recipient,
    SideConversation,
    SideMessage,
    SideMessageInput,
    SideParticipant,
    Supplier,
    SupplierAnswer,
    SupplierAsk,
)
from opsdesk.travel import public as travel


def actor() -> ActorRef:
    return ActorRef.from_principal(tenancy.current().principal)


def require_service() -> None:
    ctx = tenancy.current()
    if not ctx.is_staff and not (ctx.principal.role == "system" and ctx.agency_id):
        raise ProblemError("forbidden")


async def suppliers() -> list[Supplier]:
    require_service()
    async with db.session() as s:
        rows = await s.scalars(select(SupplierRow).order_by(SupplierRow.name))
        return [Supplier.model_validate(row) for row in rows]


async def locked(s: AsyncSession, thread_id: str) -> Thread:
    thread = await s.scalar(select(Thread).where(Thread.id == thread_id).with_for_update())
    if not thread:
        raise not_found("side conversation")
    if thread.status == "closed":
        raise ProblemError("conflict", detail="This conversation is closed.")
    return thread


async def members(s: AsyncSession, thread_id: str) -> list[Party]:
    rows = await s.scalars(select(Party).filter_by(side_conversation_id=thread_id).order_by(Party.added_at, Party.id))
    return list(rows)


def view(thread: Thread, parties: list[Party]) -> SideConversation:
    return SideConversation.model_validate(
        dict(
            id=thread.id,
            ticket_id=thread.ticket_id,
            subject=thread.subject,
            status=thread.status,
            participants=[SideParticipant.model_validate(p) for p in parties],
            created_by=thread.created_by,
            last_message_at=thread.last_message_at,
            created_at=thread.created_at,
        )
    )


def message(row: Message) -> SideMessage:
    return SideMessage.model_validate(
        dict(
            id=row.id,
            side_conversation_id=row.side_conversation_id,
            author=row.author,
            body=row.body,
            structured=row.structured,
            at=row.created_at,
        )
    )


async def list_side_conversations(
    ticket_id: str | None = None, booking_ref: str | None = None
) -> list[SideConversation]:
    if tenancy.current().principal.role != "supplier":
        require_service()
    async with db.session() as s:
        query = select(Thread).order_by(Thread.last_message_at.desc().nullslast(), Thread.id.desc())
        if ticket_id is not None:
            query = query.filter_by(ticket_id=ticket_id)
        if booking_ref is not None:
            query = query.filter_by(booking_ref=booking_ref)
        threads = (await s.scalars(query)).all()
        grouped: dict[str, list[Party]] = {row.id: [] for row in threads}
        if grouped:
            for p in await s.scalars(
                select(Party).where(Party.side_conversation_id.in_(list(grouped))).order_by(Party.added_at, Party.id)
            ):
                grouped[p.side_conversation_id].append(p)
        return [view(t, grouped[t.id]) for t in threads]


async def messages(thread_id: str) -> list[SideMessage]:
    if tenancy.current().principal.role != "supplier":
        require_service()
    async with db.session() as s:
        if not await s.get(Thread, thread_id):
            raise not_found("side conversation")
        rows = await s.scalars(
            select(Message).filter_by(side_conversation_id=thread_id).order_by(Message.created_at, Message.id)
        )
        return [message(row) for row in rows]


async def _add(s: AsyncSession, thread: Thread, people: list[Recipient], existing: set[str]) -> None:
    for person in people:
        if person.ref in existing:
            raise ProblemError("validation_failed", detail="A recipient can appear only once.")
        existing.add(person.ref)
        name = person.display_name
        if person.kind == "supplier":
            supplier = await s.get(SupplierRow, person.ref)
            if not supplier:
                raise not_found("supplier")
            name = supplier.name
        elif person.kind == "agency" and person.ref != thread.agency_id:
            raise ProblemError("validation_failed", detail="The recipient agency must match the ticket.")
        elif person.kind == "email" and ("@" not in person.ref or " " in person.ref):
            raise ProblemError("validation_failed", detail="Enter a valid recipient address.")
        s.add(
            Party(
                id=new_id("sdc"),
                agency_id=thread.agency_id,
                side_conversation_id=thread.id,
                kind=person.kind,
                ref=person.ref,
                display_name=name,
                added_at=now(),
            )
        )


async def participants(s: AsyncSession, thread: Thread, change: ParticipantChange) -> SideConversation:
    current = await members(s, thread.id)
    refs = {p.ref for p in current}
    remove = set(change.remove)
    if not remove.issubset(refs) or not (change.add or remove):
        raise ProblemError("validation_failed", detail="Select an existing recipient to remove or a new one to add.")
    if not 1 <= len(refs - remove) + len(change.add) <= 30:
        raise ProblemError("validation_failed", detail="Keep between one and 30 recipients.")
    await _add(s, thread, change.add, refs)
    for p in current:
        if p.ref in remove:
            await s.delete(p)
    await s.flush()
    data = {"add": [p.ref for p in change.add], "remove": sorted(remove)}
    await platform.audit("supply.participants.changed", "side_conversation", thread.id, data, actor(), session=s)
    await cases.append_timeline(
        thread.ticket_id,
        "supply.participants.changed",
        "Updated conversation recipients",
        {"side_conversation_id": thread.id, **data},
        actor(),
    )
    return view(thread, await members(s, thread.id))


async def update_participants(thread_id: str, change: ParticipantChange) -> SideConversation:
    if not tenancy.current().is_staff:
        raise ProblemError("forbidden")
    async with cases.transaction() as s:
        return await participants(s, await locked(s, thread_id), change)


async def create(s: AsyncSession, body: OpenConversation) -> Thread:
    require_service()
    ticket = await cases.get_ticket(body.ticket_id)
    thread = Thread(
        id=new_id("sdc"),
        ticket_id=ticket.id,
        agency_id=ticket.agency_id,
        booking_ref=ticket.booking_ref,
        subject=body.subject,
        status="open",
        created_by=actor().model_dump(mode="json"),
        created_at=now(),
    )
    s.add(thread)
    await participants(s, thread, ParticipantChange(add=body.participants))
    return thread


async def open_side_conversation(body: OpenConversation) -> SideConversation:
    async with cases.transaction() as s:
        thread = await create(s, body)
        if body.first_message:
            await _staff_message(s, thread, body.first_message)
        return view(thread, await members(s, thread.id))


async def post(s: AsyncSession, thread: Thread, body: SideMessageInput, author: ActorRef) -> SideMessage:
    at = now()
    row = Message(
        id=new_id("sdm"),
        side_conversation_id=thread.id,
        agency_id=thread.agency_id,
        author=author.model_dump(mode="json"),
        created_at=at,
        body=body.body,
        structured=body.structured.model_dump(mode="json") if body.structured else None,
    )
    thread.last_message_at = at
    thread.status = "answered" if author.type == "supplier" else "awaiting_reply"
    s.add(row)
    event = SideMessageAdded(
        side_conversation_id=thread.id, ticket_id=thread.ticket_id, message_id=row.id, author_kind=author.type
    )
    await publish(s, event.event_type, row.id, thread.agency_id, author, event)
    await cases.append_timeline(
        thread.ticket_id,
        event.event_type,
        "Supplier replied" if author.type == "supplier" else "Sent a side message",
        event.model_dump(),
        author,
    )
    return message(row)


async def _staff_message(s: AsyncSession, thread: Thread, body: SideMessageInput) -> SideMessage:
    ask = body.structured
    if ask:
        if not isinstance(ask, SupplierAsk) or ask.kind == "waiver_request" or "waiver_id" in ask.details:
            raise ProblemError("validation_failed", detail="Use the waiver endpoint for a waiver request.")
        booking = await travel.get_booking(ask.booking_ref)
        if thread.booking_ref not in (None, booking.booking_ref) or booking.agency_id != thread.agency_id:
            raise ProblemError("validation_failed", detail="The booking must match the ticket.")
        thread.booking_ref = booking.booking_ref
    if actor().type == "ai_agent":
        latest = await s.scalar(
            select(Message.created_at)
            .where(Message.side_conversation_id == thread.id, Message.author["type"].astext == "ai_agent")
            .order_by(Message.created_at.desc())
            .limit(1)
        )
        if latest and now() < latest + timedelta(hours=24):
            allowed = latest + timedelta(hours=24)
            raise ProblemError("conflict", detail=f"The next supplier nudge is allowed at {allowed.isoformat()}.")
    return await post(s, thread, body, actor())


async def supplier_scope(thread_id: str) -> tuple[str, str]:
    """Derive scope from a supplier-visible thread. Recheck membership under the write lock."""
    ctx = tenancy.current()
    if ctx.principal.role != "supplier" or not ctx.supplier_id:
        raise ProblemError("forbidden")
    async with db.session() as s:
        row = await s.get(Thread, thread_id)
        supplier = await s.get(SupplierRow, ctx.supplier_id)
        if not row or not supplier or not supplier.portal_enabled:
            raise not_found("side conversation")
        return row.agency_id, ctx.supplier_id


async def check_supplier(s: AsyncSession, thread_id: str, supplier_id: str) -> None:
    if not any(p.kind == "supplier" and p.ref == supplier_id for p in await members(s, thread_id)):
        raise not_found("side conversation")


async def send_message(thread_id: str, body: SideMessageInput) -> SideMessage:
    if tenancy.current().principal.role == "supplier":
        if body.structured and (
            not isinstance(body.structured, SupplierAnswer) or "waiver_id" in body.structured.details
        ):
            raise ProblemError("validation_failed", detail="Use the decision endpoint for waivers.")
        author = actor()
        agency, supplier = await supplier_scope(thread_id)
        with tenancy.use(tenancy.system_principal(agency)):
            async with cases.transaction() as s:
                thread = await locked(s, thread_id)
                await check_supplier(s, thread_id, supplier)
                return await post(s, thread, body, author)
    require_service()
    async with cases.transaction() as s:
        return await _staff_message(s, await locked(s, thread_id), body)
