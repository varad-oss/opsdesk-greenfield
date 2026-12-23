"""Tickets: every read and change, for the API, the agent tools and cases.public.

Each function runs in one transaction. Functions called inside another one join it, so a change, its timeline
entry, its event and its idempotency record are saved together or not at all.
"""

from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping, Sequence
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta
from typing import Any, get_args

from pydantic import BaseModel
from sqlalchemy import insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.cases import bookings, events, intents, repository, transitions
from opsdesk.cases.models import DoneOnceRow, EscalationRow, MessageRow, RatingRow, TicketRow, TimelineRow
from opsdesk.cases.repository import Condition, Found, Sort
from opsdesk.cases.rules import (
    AGENCY_TIMELINE,
    MESSAGE_LABELS,
    REOPEN_WINDOW,
    can_operate,
    default_priority,
    triage_queue,
)
from opsdesk.cases.schemas import (
    CreateTicket,
    Escalation,
    EscalationItem,
    EscalationState,
    EscalationSummary,
    IntentCode,
    LinkedTicket,
    LinkReason,
    MessageKind,
    OpenCounts,
    Rating,
    ThemeActivity,
    Ticket,
    TicketFilters,
    TicketLink,
    TicketMessage,
    TicketPatch,
    TicketStatus,
    TimelineEvent,
    ViewCount,
)
from opsdesk.core import db, tenancy
from opsdesk.core.errors import FieldError, ProblemError, not_found
from opsdesk.core.events import EventPayload, publish
from opsdesk.core.ids import new_id
from opsdesk.core.pagination import Page, PageParams
from opsdesk.core.tenancy import STAFF_ROLES, Principal, Region, Role
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef
from opsdesk.iam import public as iam
from opsdesk.platform.public import audit
from opsdesk.sla.public import TicketSla, evaluate

ESCALATION_ROLES: frozenset[Role] = frozenset({"escalation_manager", "ops_lead", "admin"})
_active: ContextVar[tuple[Principal, AsyncSession] | None] = ContextVar("cases_transaction", default=None)


@asynccontextmanager
async def transaction() -> AsyncIterator[AsyncSession]:
    principal = tenancy.current().principal
    active = _active.get()
    if active is not None and active[0] == principal:
        yield active[1]
        return
    async with db.session() as session:
        token = _active.set((principal, session))
        try:
            yield session
        finally:  # before the commit and the event handlers, which must not see this session
            _active.reset(token)


async def once[T: BaseModel](action: str, key: str | None, answer: type[T], run: Callable[[], Awaitable[T]]) -> T:
    """Run a write one time per user, action and key. A retry gets the first answer; a failed try does not count."""
    principal = tenancy.current().principal
    # Someone with neither an agency nor a staff role (a supplier) sees no ticket, so run() refuses them by itself.
    if key is None or not (principal.is_staff or principal.agency_id):
        return await run()
    identity = {"actor": principal.user_id or principal.role, "action": action, "key": key}
    async with transaction() as session:
        # A simultaneous retry waits here until the first one commits or rolls back.
        claim = pg_insert(DoneOnceRow).values(**identity, agency_id=principal.agency_id, created_at=now())
        claimed = await session.execute(claim.on_conflict_do_nothing().returning(DoneOnceRow.key))
        mine = [getattr(DoneOnceRow, name) == value for name, value in identity.items()]
        if claimed.scalar_one_or_none() is None:
            return answer.model_validate(await session.scalar(select(DoneOnceRow.answer).where(*mine)))
        result = await run()
        await session.execute(update(DoneOnceRow).where(*mine).values(answer=result.model_dump(mode="json")))
        return result


# Turning rows into DTOs


def _sla(row: TicketRow) -> TicketSla:
    return evaluate(
        created_at=row.created_at,
        priority=row.priority,  # type: ignore[arg-type]
        status=row.status,
        intent_code=row.intent_code,
        lcd_at=row.lcd_at,
        check_in_at=row.check_in_at,
        resolved_at=row.resolved_at,
    )


def set_due(row: TicketRow) -> None:
    due_at = _sla(row).resolution_due_at
    assert due_at is not None
    row.due_at = due_at


def _ticket(found: Found) -> Ticket:
    row, escalation, linked_count = found
    fields = {name: getattr(row, name) for name in Ticket.model_fields if hasattr(row, name)}
    summary = None
    if escalation is not None:
        summary = EscalationSummary(
            escalation_id=escalation.id,
            state=escalation.state,
            to_user_id=escalation.to_user_id,
            escalated_at=escalation.created_at,
        )
    return Ticket(**fields, sla=_sla(row), escalation=summary, linked_count=linked_count)


def _dto[T: BaseModel](model: type[T], row: object) -> T:
    return model.model_validate(row, from_attributes=True)


# Reading


async def get_ticket(ticket_id: str) -> Ticket:
    async with transaction() as session:
        found = await repository.tickets(session, [TicketRow.id == ticket_id])
    if not found:
        raise not_found("ticket")
    return _ticket(found[0])


async def find_tickets(filters: TicketFilters | None = None, limit: int | None = None) -> list[Ticket]:
    async with transaction() as session:
        found = await repository.tickets(session, repository.matching(filters or TicketFilters()), limit=limit)
        return [_ticket(f) for f in found]


async def count_tickets(filters: TicketFilters) -> int:
    async with transaction() as session:
        return await repository.count(session, repository.matching(filters))


async def open_load() -> dict[str, int]:
    """How many unfinished tickets each person has, over every agency."""
    async with transaction() as session:
        return await repository.open_load(session)


async def open_counts() -> OpenCounts:
    async with transaction() as session:
        return await repository.open_counts(session)


async def agencies_with_open_tickets() -> list[str]:
    async with transaction() as session:
        return await repository.agencies_with_open_tickets(session)


async def export(filters: TicketFilters) -> AsyncIterator[list[dict[str, Any]]]:
    # Not transaction(): this one stays open for as long as the reader takes.
    async with db.session() as session:
        async for chunk in repository.export(session, filters):
            yield chunk


async def agencies_with_tickets_since(since: datetime) -> list[str]:
    async with transaction() as session:
        return await repository.agencies_with_tickets_since(session, since)


async def theme_activity(since: datetime, length: timedelta) -> list[ThemeActivity]:
    async with transaction() as session:
        return await repository.theme_activity(session, since, length)


async def tickets_since(since: datetime, page: PageParams, theme_id: str | None = None) -> Page[Ticket]:
    return await ticket_page(TicketFilters(theme_id=theme_id), page, where=[TicketRow.created_at >= since])


async def set_themes(themes: Mapping[str, list[str]]) -> None:
    """Sorting tickets into themes is not work on the ticket, so it leaves the updated time alone."""
    async with transaction() as session:
        for ticket_id, theme_ids in themes.items():
            await session.execute(update(TicketRow).where(TicketRow.id == ticket_id).values(theme_ids=theme_ids))


async def at_risk() -> list[Ticket]:
    """Every unfinished ticket that is at risk or breached, the most urgent first."""
    found: list[Ticket] = []
    cursor = None
    while True:
        page = await view("at_risk", PageParams(limit=200, cursor=cursor))
        found += page.items
        cursor = page.next_cursor
        if cursor is None:
            return found


async def ticket_page(
    filters: TicketFilters, page: PageParams, sort: Sort = "-created_at", where: Sequence[Condition] = ()
) -> Page[Ticket]:
    async with transaction() as session:
        conditions = [*repository.matching(filters), *where]
        found, cursor = await repository.ticket_page(session, conditions, sort, page)
        return Page(items=[_ticket(f) for f in found], next_cursor=cursor)


# No agency or hotel is in the region "global", so no ticket ever is: the global view is the whole world, every region
# and the tickets that have none.
WORLDWIDE = "region:global"


# Browse's views can include resolved and closed tickets; the work queues never do.
BROWSE_KINDS = ("all", "region", "intent")


async def view(name: str, page: PageParams, *, finished: bool = False) -> Page[Ticket]:
    kind, _, value = name.partition(":")
    sort: Sort = "-created_at"
    where: list[Condition] = [] if finished and kind in BROWSE_KINDS else [repository.UNFINISHED]
    if kind == "linked" and value:
        async with transaction() as session:
            ids = [found[0].id for found in await repository.linked(session, value)]
        where = [TicketRow.id.in_(ids)]
    elif name == "all" or name == WORLDWIDE:
        pass
    elif kind == "region" and value in get_args(Region):
        where.append(TicketRow.region == value)
    elif kind == "intent" and value in get_args(IntentCode):
        where.append(TicketRow.intent_code == value)
    elif name == "mine":
        where.append(TicketRow.assignee_id == tenancy.current().principal.user_id)
    elif name == "triage":
        where += repository.IN_TRIAGE
    elif name == "escalations":
        where.append(TicketRow.status == "escalated")
    elif name == "at_risk":
        where.append(repository.sla_state().in_(["at_risk", "breached"]))
        sort = "due_at"
    else:
        raise ProblemError("validation_failed", errors=[FieldError(field="path.view", message="Unknown view")])
    return await ticket_page(TicketFilters(), page, sort, where)


async def view_counts(*, finished: bool = False) -> list[ViewCount]:
    """Tickets in all, each region:{region} and each intent:{code}, zeros included: unfinished ones, or every one."""
    async with transaction() as session:
        regions = await repository.count_by(session, TicketRow.region, finished=finished)
        types = await repository.count_by(session, TicketRow.intent_code, finished=finished)
    everything = sum(regions.values())
    in_region = {f"region:{region}": regions.get(region, 0) for region in get_args(Region)} | {WORLDWIDE: everything}
    return [
        ViewCount(view="all", count=everything),
        *(ViewCount(view=view, count=count) for view, count in in_region.items()),
        *(ViewCount(view=f"intent:{intent.code}", count=types.get(intent.code, 0)) for intent in intents.INTENTS),
    ]


# The most telling reason first: it is the one shown when several apply.
REASONS: tuple[LinkReason, ...] = ("duplicate", "same_booking", "case_group", "same_agency_intent")


def _reason(ticket: Ticket, other: Ticket, duplicates: dict[str, float]) -> tuple[LinkReason, float]:
    if other.id in duplicates:
        return "duplicate", duplicates[other.id]
    if ticket.booking_ref and other.booking_ref == ticket.booking_ref:
        return "same_booking", 1.0
    if ticket.case_group_id and other.case_group_id == ticket.case_group_id:
        return "case_group", 1.0
    return "same_agency_intent", 0.5


async def linked(ticket_id: str) -> list[LinkedTicket]:
    """The strongest reason first, then the newest ticket."""
    async with transaction() as session:
        ticket = await get_ticket(ticket_id)
        others = [_ticket(found) for found in await repository.linked(session, ticket_id)]
        duplicates = await repository.duplicates(session, ticket_id)
    result = []
    for other in others:
        reason, score = _reason(ticket, other, duplicates)
        created_at = max(ticket.created_at, other.created_at)
        link = TicketLink(
            ticket_id=ticket.id, linked_ticket_id=other.id, reason=reason, score=score, created_at=created_at
        )
        result.append(LinkedTicket(ticket=other, link=link))
    return sorted(result, key=lambda entry: REASONS.index(entry.link.reason))


async def messages(ticket_id: str, page: PageParams) -> Page[TicketMessage]:
    async with transaction() as session:
        await get_ticket(ticket_id)
        where = [MessageRow.ticket_id == ticket_id]
        if not tenancy.current().is_staff:
            where.append(MessageRow.kind == "public")
        found, cursor = await repository.entries(session, MessageRow, where, page)
        return Page(items=[_dto(TicketMessage, row) for row in found], next_cursor=cursor)


async def timeline(ticket_id: str, page: PageParams) -> Page[TimelineEvent]:
    staff = tenancy.current().is_staff
    async with transaction() as session:
        await get_ticket(ticket_id)
        where = [TimelineRow.ticket_id == ticket_id]
        if not staff:
            where.append(TimelineRow.type.in_(AGENCY_TIMELINE))
        found, cursor = await repository.entries(session, TimelineRow, where, page)
        items = [_dto(TimelineEvent, row) for row in found]
    if not staff:
        items = [item.model_copy(update={"data": {}}) for item in items]
    return Page(items=items, next_cursor=cursor)


async def escalations(state: EscalationState | None) -> list[EscalationItem]:
    """Newest first."""
    async with transaction() as session:
        query = select(EscalationRow).order_by(EscalationRow.created_at.desc(), EscalationRow.id.desc())
        if state:
            query = query.where(EscalationRow.state == state)
        rows = (await session.execute(query)).scalars().all()
        found = await repository.tickets(session, [TicketRow.id.in_({row.ticket_id for row in rows})])
        tickets = {f[0].id: _ticket(f) for f in found}
    return [EscalationItem(**_dto(Escalation, row).model_dump(), ticket=tickets[row.ticket_id]) for row in rows]


# Writing


def _actor(actor: ActorRef | None) -> ActorRef:
    return actor or ActorRef.from_principal(tenancy.current().principal)


async def _lock(session: AsyncSession, ticket_id: str, operate: bool = True) -> TicketRow:
    """The ticket, for changing it. A foreign ticket is not found rather than forbidden."""
    row = await repository.lock_ticket(session, ticket_id)
    if row is None:
        raise not_found("ticket")
    if operate and not can_operate(tenancy.current().principal):
        raise ProblemError("forbidden")
    return row


async def _publish(session: AsyncSession, row: TicketRow, payload: EventPayload, actor: ActorRef | None) -> None:
    await publish(session, payload.event_type, row.id, row.agency_id, _actor(actor), payload)


async def _record(
    session: AsyncSession,
    row: TicketRow,
    type: str,
    summary: str,
    data: dict[str, Any] | None = None,
    actor: ActorRef | None = None,
) -> TimelineEvent:
    event = TimelineEvent(
        id=new_id("tle"), ticket_id=row.id, type=type, actor=_actor(actor), summary=summary, data=data or {}, at=now()
    )
    values = event.model_dump() | {"data": event.model_dump(mode="json")["data"], "agency_id": row.agency_id}
    await session.flush()  # the ticket must exist first
    await session.execute(insert(TimelineRow).values(**values))
    return event


async def _move(
    session: AsyncSession, row: TicketRow, to: TicketStatus, reason: str | None, actor: ActorRef | None
) -> None:
    before: TicketStatus = row.status  # type: ignore[assignment]
    transitions.check_ticket(before, to)
    row.status, row.updated_at = to, now()
    if to == "resolved":
        row.resolved_at = now()
    elif to == "open":
        row.resolved_at = None
    data = {"from": before, "to": to} | ({"reason": reason} if reason else {})
    await _record(session, row, "ticket.status_changed", f"Status: {before} to {to}", data, actor)
    await _publish(session, row, events.TicketStatusChanged(ticket_id=row.id, from_=before, to=to), actor)


async def create_ticket(new: CreateTicket, key: str | None = None) -> Ticket:
    context = tenancy.current()
    if not context.is_staff and context.agency_id != new.agency_id:
        raise not_found("agency")
    details = await bookings.look_up(new.booking_ref, new.agency_id, new.booking_item_id)
    intent_code, intent_source, intent_confidence = await intents.decide(new)

    async def run() -> Ticket:
        async with transaction() as session:
            fields = new.model_dump(exclude={"attachment_document_ids", "priority", "intent_code", "intent_source"})
            at = now()
            row = TicketRow(
                **fields,
                **vars(details),
                id=new_id("tkt"),
                ticket_number=await repository.next_number(session),
                priority=new.priority or default_priority(details.check_in_at, intent_code),
                status="new",
                intent_code=intent_code,
                intent_source=intent_source,
                intent_confidence=intent_confidence,
                queue=triage_queue(details.region),
                created_by=_actor(None).model_dump(),
                theme_ids=[],
                created_at=at,
                updated_at=at,
            )
            set_due(row)
            session.add(row)
            await _record(session, row, "ticket.created", f"{row.ticket_number} created")
            payload = {name: getattr(row, name) for name in events.TicketCreated.model_fields if name != "ticket_id"}
            await _publish(session, row, events.TicketCreated(ticket_id=row.id, **payload), None)
            if new.attachment_document_ids:
                await _add_message(session, row, "public", new.description, None, new.attachment_document_ids)
            return await get_ticket(row.id)

    return await once("create", key, Ticket, run)


async def update_ticket(ticket_id: str, patch: TicketPatch) -> Ticket:
    changes = patch.model_dump(exclude_none=True)
    async with transaction() as session:
        row = await _lock(session, ticket_id, operate=bool(set(changes) - {"title", "description"}))
        names = sorted(name for name, value in changes.items() if getattr(row, name) != value)
        if names:
            old_intent = row.intent_code
            change = {"from": old_intent, "from_source": row.intent_source, "from_confidence": row.intent_confidence}
            for name in names:
                setattr(row, name, changes[name])
            row.updated_at = now()
            others = [name for name in names if name != "intent_code"]
            if others:
                await _record(session, row, "ticket.updated", f"Changed {', '.join(others)}", {"changed": others})
            if "intent_code" in names:
                by_agent = tenancy.current().principal.acting_as == "ai_agent"
                row.intent_source, row.intent_confidence = "agent" if by_agent else "manual", None
                summary = f"Type changed from {intents.LABELS[old_intent]} to {intents.LABELS[row.intent_code]}"
                await _record(session, row, "ticket.updated", summary, {"changed": ["intent_code"]})
                change |= {"to": row.intent_code, "to_source": row.intent_source}
                await audit("cases.intent_changed", "ticket", row.id, change, _actor(None), session)
            set_due(row)
            await _publish(session, row, events.TicketUpdated(ticket_id=row.id, changed=names), None)
        return await get_ticket(ticket_id)


async def set_status(
    ticket_id: str, to: TicketStatus, reason: str | None = None, actor: ActorRef | None = None
) -> Ticket:
    async with transaction() as session:
        row = await _lock(session, ticket_id)
        transitions.check_manual_status(row.status, to)  # type: ignore[arg-type]
        await _move(session, row, to, reason, actor)
        return await get_ticket(ticket_id)


async def _add_message(
    session: AsyncSession,
    row: TicketRow,
    kind: MessageKind,
    body: str,
    author: ActorRef | None,
    attachment_document_ids: Iterable[str],
) -> TicketMessage:
    message = TicketMessage(
        id=new_id("msg"),
        ticket_id=row.id,
        kind=kind,
        author=_actor(author),
        body=body,
        attachment_document_ids=list(attachment_document_ids),
        created_at=now(),
    )
    # A plain insert: reading the row back would fail, since an agency's assistant cannot see internal notes.
    await session.execute(insert(MessageRow).values(**message.model_dump(), agency_id=row.agency_id))
    row.updated_at = now()
    await _record(session, row, f"message.{kind}", MESSAGE_LABELS[kind], {"message_id": message.id}, author)
    await _publish(session, row, events.MessageAdded(ticket_id=row.id, message_id=message.id, kind=kind), author)
    return message


async def add_message(
    ticket_id: str,
    kind: MessageKind,
    body: str,
    author: ActorRef | None = None,
    attachment_document_ids: Iterable[str] = (),
) -> TicketMessage:
    principal = tenancy.current().principal
    async with transaction() as session:
        row = await _lock(session, ticket_id, operate=kind != "public")
        message = await _add_message(session, row, kind, body, author, attachment_document_ids)
        from_agency = kind == "public" and principal.role == "agency_user" and principal.acting_as == "human"
        recently = row.resolved_at is not None and now() - row.resolved_at <= REOPEN_WINDOW
        if (principal.is_staff and row.status == "new") or (from_agency and row.status == "resolved" and recently):
            await _move(session, row, "open", None, None)
        return message


async def rating(ticket_id: str) -> Rating | None:
    async with transaction() as session:
        await get_ticket(ticket_id)
        row = await session.get(RatingRow, ticket_id)
        return Rating.model_validate(row, from_attributes=True) if row else None


async def rate(ticket_id: str, score: int, comment: str | None) -> Rating:
    """Replaces an earlier rating of the same ticket."""
    async with transaction() as session:
        row = await _lock(session, ticket_id, operate=False)
        if row.status not in ("resolved", "closed"):
            raise ProblemError("conflict", detail="Only a resolved ticket can be rated.")
        given = Rating(ticket_id=row.id, score=score, comment=comment, rated_at=now())
        values = given.model_dump()
        claim = pg_insert(RatingRow).values(**values, agency_id=row.agency_id)
        await session.execute(claim.on_conflict_do_update(index_elements=[RatingRow.ticket_id], set_=values))
        await _record(session, row, "ticket.rated", f"Rated {score} out of 5", {"score": score})
        return given


async def assign(
    ticket_id: str,
    assignee_id: str | None,
    queue: str | None = None,
    actor: ActorRef | None = None,
    routing_decision_id: str | None = None,
) -> Ticket:
    async with transaction() as session:
        row = await _lock(session, ticket_id)
        if row.status in ("resolved", "closed"):
            raise ProblemError("conflict", detail=f"A {row.status} ticket cannot be assigned.")
        row.assignee_id, row.queue, row.updated_at = assignee_id, queue or triage_queue(row.region), now()
        data = {"assignee_id": assignee_id, "queue": row.queue, "routing_decision_id": routing_decision_id}
        summary = f"Assigned to {assignee_id}" if assignee_id else f"Moved to {row.queue}"
        await _record(session, row, "ticket.assigned", summary, data, actor)
        await _publish(session, row, events.TicketAssigned.model_validate({"ticket_id": row.id} | data), actor)
        if row.status == "new":
            await _move(session, row, "open", None, actor)
        return await get_ticket(ticket_id)


async def escalate(
    ticket_id: str,
    reason: str,
    actor: ActorRef | None = None,
    brief_id: str | None = None,
    to_user_id: str | None = None,
) -> Escalation:
    async with transaction() as session:
        row = await _lock(session, ticket_id)
        await _move(session, row, "escalated", None, actor)
        escalation = Escalation(
            id=new_id("esc"),
            ticket_id=row.id,
            from_user_id=tenancy.current().principal.user_id or "system",
            to_user_id=to_user_id,
            reason=reason,
            state="open",
            brief_id=brief_id,
            created_at=now(),
        )
        session.add(EscalationRow(**escalation.model_dump(), agency_id=row.agency_id))
        row.escalation_id, row.queue, row.assignee_id = escalation.id, "escalations", to_user_id
        data = {"escalation_id": escalation.id, "reason": reason, "to_user_id": to_user_id}
        await _record(session, row, "ticket.escalated", "Escalated", data, actor)
        payload = events.TicketEscalated(ticket_id=row.id, escalation_id=escalation.id, to_user_id=to_user_id)
        await _publish(session, row, payload, actor)
        return escalation


async def move_escalation(escalation_id: str, to: EscalationState, note: str | None = None) -> Escalation:
    async with transaction() as session:
        query = select(EscalationRow).where(EscalationRow.id == escalation_id)
        escalation = (await session.execute(query)).scalar_one_or_none()
        if escalation is None:
            raise not_found("escalation")
        row = await _lock(session, escalation.ticket_id)  # the ticket's lock covers its escalations
        await session.refresh(escalation)
        transitions.check_escalation(escalation.state, to)  # type: ignore[arg-type]
        escalation.state = to
        user_id = tenancy.current().principal.user_id
        if to == "accepted":
            escalation.to_user_id = row.assignee_id = user_id
            row.updated_at = now()
            changed = events.TicketUpdated(ticket_id=row.id, changed=["assignee_id", "escalation"])
            await _publish(session, row, changed, None)
        elif to == "resolved":
            await _move(session, row, "resolved", note, None)
        elif to == "returned":
            row.assignee_id, row.queue = None, triage_queue(row.region)
            await _move(session, row, "open", note, None)
        data = {"escalation_id": escalation_id} | ({"note": note} if note else {})
        await _record(session, row, f"escalation.{to}", f"Escalation {to}", data)
        return _dto(Escalation, escalation)


async def append_timeline(
    ticket_id: str, type: str, summary: str, data: dict[str, Any] | None = None, actor: ActorRef | None = None
) -> TimelineEvent:
    async with transaction() as session:
        row = await _lock(session, ticket_id, operate=False)
        return await _record(session, row, type, summary, data, actor)


# People named in a request. Only staff name other people, and only staff can look them up.


async def _user_or_refuse(user_id: str, field: str, message: str, fits: Callable[[iam.User], bool]) -> None:
    try:
        user = await iam.get_user(user_id)
    except ProblemError:
        user = None
    if user is None or not user.is_active or not fits(user):
        raise ProblemError("validation_failed", errors=[FieldError(field=field, message=message)])


async def check_requester(agency_id: str, requester_id: str) -> None:
    message = "Not a user of this agency"
    await _user_or_refuse(requester_id, "body.requester_id", message, lambda user: user.agency_id == agency_id)


async def check_assignee(user_id: str) -> None:
    await _user_or_refuse(user_id, "body.assignee_id", "Not a staff member", lambda user: user.role in STAFF_ROLES)


async def check_escalation_target(user_id: str | None) -> None:
    if user_id is not None and tenancy.current().is_staff:
        message = "Cannot take escalations"
        await _user_or_refuse(user_id, "body.to_user_id", message, lambda user: user.role in ESCALATION_ROLES)
