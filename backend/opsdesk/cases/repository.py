"""Queries on the cases schema. Row-level security limits every result to the current principal."""

from collections.abc import AsyncIterator, Sequence
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import ColumnElement, Interval, and_, case, func, literal, literal_column, or_, select, text, tuple_
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, aliased

from opsdesk.cases.models import (
    ArchivedTicketRow,
    DuplicateRow,
    EscalationRow,
    MessageRow,
    TicketRow,
    TimelineRow,
    ticket_number_seq,
)
from opsdesk.cases.rules import LINK_WINDOW
from opsdesk.cases.schemas import OpenCounts, ThemeActivity, TicketFilters
from opsdesk.core.errors import FieldError, ProblemError
from opsdesk.core.pagination import PageParams, decode_cursor, encode_cursor
from opsdesk.core.time import iso_z, now, to_utc
from opsdesk.sla.public import POLICIES

Sort = Literal["created_at", "-created_at", "updated_at", "-updated_at", "due_at"]
Found = tuple[TicketRow, EscalationRow | None, int]
Condition = ColumnElement[bool]
TicketTable = type[TicketRow] | type[ArchivedTicketRow]

UNFINISHED: Condition = TicketRow.status.not_in(["resolved", "closed"])
IN_TRIAGE: tuple[Condition, ...] = (TicketRow.assignee_id.is_(None), TicketRow.status != "escalated")


def linked_to(ticket: Any, other: Any) -> Condition:
    """Same booking, same message, the same intent within 30 days, or a probable duplicate. Always within one agency."""
    near = other.created_at.between(ticket.created_at - LINK_WINDOW, ticket.created_at + LINK_WINDOW)
    return and_(
        other.id != ticket.id,
        other.agency_id == ticket.agency_id,
        or_(
            other.booking_ref == ticket.booking_ref,
            other.case_group_id == ticket.case_group_id,
            and_(other.intent_code == ticket.intent_code, near),
            other.id.in_(select(DuplicateRow.other_id).where(DuplicateRow.ticket_id == ticket.id)),
        ),
    )


def sla_state(table: TicketTable = TicketRow) -> ColumnElement[str]:
    """sla.public.evaluate in SQL. tests/cases/test_storage.py checks that the two agree."""
    remaining = table.due_at - literal(now())
    quarter = (table.due_at - table.created_at).op("/", precedence=8, return_type=Interval())(literal_column("4"))
    window = func.greatest(quarter, literal(timedelta(minutes=60)))
    pausable = [priority for priority, policy in POLICIES.items() if policy.pausable_in_pending]
    return case(
        (table.resolved_at <= table.due_at, "met"),
        (table.resolved_at.is_not(None), "breached"),
        (and_(table.status == "pending", table.priority.in_(pausable)), "paused"),
        (remaining <= literal(timedelta(0)), "breached"),
        (remaining <= window, "at_risk"),
        else_="ok",
    )


def matching(filters: TicketFilters, table: TicketTable = TicketRow) -> list[Condition]:
    wanted = filters.model_dump(exclude_none=True)
    conditions: list[Condition] = []
    if q := wanted.pop("q", None):
        columns = (table.ticket_number, table.title, table.description, table.booking_ref)
        conditions.append(or_(*(column.icontains(q, autoescape=True) for column in columns)))
    if since := wanted.pop("updated_since", None):
        conditions.append(table.updated_at >= since)
    if state := wanted.pop("sla_state", None):
        conditions.append(sla_state(table) == state)
    if theme_id := wanted.pop("theme_id", None):
        conditions.append(table.theme_ids.contains([theme_id]))
    return conditions + [getattr(table, name) == value for name, value in wanted.items()]


async def tickets(
    session: AsyncSession, where: Sequence[Condition], sort: Sort = "-created_at", limit: int | None = None
) -> list[Found]:
    other = aliased(TicketRow)
    linked_count = select(func.count()).where(linked_to(TicketRow, other)).correlate(TicketRow).scalar_subquery()
    column, descending = _order(sort)
    query = (
        select(TicketRow, EscalationRow, linked_count)
        .outerjoin(EscalationRow, EscalationRow.id == TicketRow.escalation_id)
        .where(*where)
        .order_by(*(c.desc() if descending else c.asc() for c in (column, TicketRow.id)))
        .limit(limit)
    )
    return [(row[0], row[1], row[2]) for row in (await session.execute(query)).all()]


async def count(session: AsyncSession, where: Sequence[Condition]) -> int:
    return (await session.execute(select(func.count()).select_from(TicketRow).where(*where))).scalar_one()


async def count_by(
    session: AsyncSession, column: InstrumentedAttribute[Any], *, finished: bool = False
) -> dict[Any, int]:
    """Tickets counted by the value of one column, in one query: unfinished ones, or every one with `finished`."""
    query = select(column, func.count()).select_from(TicketRow).group_by(column)
    if not finished:
        query = query.where(UNFINISHED)
    return {value: number for value, number in (await session.execute(query)).all()}


async def count_by_region_and_intent(
    session: AsyncSession, *, finished: bool = False
) -> tuple[dict[Any, int], dict[Any, int]]:
    """Tickets counted by region and by intent_code in a single scan using PostgreSQL GROUPING SETS."""
    query = (
        select(
            func.grouping(TicketRow.region),
            TicketRow.region,
            TicketRow.intent_code,
            func.count(),
        )
        .select_from(TicketRow)
        .group_by(func.grouping_sets(tuple_(TicketRow.region), tuple_(TicketRow.intent_code)))
    )
    if not finished:
        query = query.where(UNFINISHED)
    regions: dict[Any, int] = {}
    types: dict[Any, int] = {}
    for g_region, region, intent_code, number in (await session.execute(query)).all():
        if g_region == 0:
            regions[region] = number
        else:
            types[intent_code] = number
    return regions, types


async def open_load(session: AsyncSession) -> dict[str, int]:
    rows = await session.execute(text("SELECT user_id, tickets FROM cases.open_load()"))
    return {row.user_id: row.tickets for row in rows}


async def open_counts(session: AsyncSession) -> OpenCounts:
    state, triage = sla_state(), and_(*IN_TRIAGE)
    query = select(state, func.count(), func.count().filter(triage)).where(UNFINISHED).group_by(state)
    rows = (await session.execute(query)).all()
    return OpenCounts(states={name: count for name, count, _ in rows}, in_triage=sum(row[2] for row in rows))


async def agencies_with_open_tickets(session: AsyncSession) -> list[str]:
    return list(await session.scalars(text("SELECT agency_id FROM cases.agencies_with_open_tickets()")))


async def agencies_with_tickets_since(session: AsyncSession, since: datetime) -> list[str]:
    query = text("SELECT agency_id FROM cases.agencies_with_tickets_since(:since)")
    return list(await session.scalars(query, {"since": since}))


THEME_SAMPLES = 5


async def theme_activity(session: AsyncSession, since: datetime, length: timedelta) -> list[ThemeActivity]:
    themed = (
        select(
            TicketRow.id, TicketRow.created_at, func.jsonb_array_elements_text(TicketRow.theme_ids).label("theme_id")
        )
        .where(TicketRow.created_at >= since - length)
        .subquery()
    )
    recent = themed.c.created_at >= since
    newest = func.array_agg(aggregate_order_by(themed.c.id, themed.c.created_at.desc(), themed.c.id.desc()))
    query = select(
        themed.c.theme_id,
        func.count().filter(recent).label("tickets"),
        func.count().filter(~recent).label("tickets_before"),
        newest.filter(recent).label("ids"),
    ).group_by(themed.c.theme_id)
    return [
        ThemeActivity(
            theme_id=row.theme_id,
            tickets=row.tickets,
            tickets_before=row.tickets_before,
            latest_ticket_ids=(row.ids or [])[:THEME_SAMPLES],
        )
        for row in await session.execute(query)
    ]


EXPORTED = (
    "id", "ticket_number", "agency_id", "requester_id", "title", "description", "intent_code", "priority", "status",
    "booking_ref", "check_in_at", "lcd_at", "region", "assignee_id", "queue", "case_group_id", "created_via",
    "theme_ids", "tags", "created_at", "updated_at", "resolved_at",
)  # fmt: skip
EXPORT_CHUNK = 2000


async def export(session: AsyncSession, filters: TicketFilters) -> AsyncIterator[list[dict[str, Any]]]:
    """Live tickets, then archived ones, each newest first. Rows come from a cursor on the server, chunk by chunk."""
    tables: tuple[TicketTable, ...] = (TicketRow, ArchivedTicketRow)
    for table in tables:
        columns = [getattr(table, name) for name in EXPORTED]
        query = (
            select(*columns, sla_state(table).label("sla_state"), table.due_at.label("sla_due_at"))
            .where(*matching(filters, table))
            .order_by(table.created_at.desc(), table.id.desc())
            .execution_options(yield_per=EXPORT_CHUNK)
        )
        async for chunk in (await session.stream(query)).mappings().partitions():
            yield [dict(row) for row in chunk]


def _order(sort: Sort) -> tuple[InstrumentedAttribute[datetime], bool]:
    return getattr(TicketRow, sort.removeprefix("-")), sort.startswith("-")


async def ticket_page(
    session: AsyncSession, where: Sequence[Condition], sort: Sort, page: PageParams
) -> tuple[list[Found], str | None]:
    """Keyset paging, so tickets that arrive meanwhile do not shift the pages."""
    column, descending = _order(sort)
    conditions = list(where)
    if page.cursor:
        at, last_id = decode_cursor(page.cursor, 2)
        try:
            after = tuple_(literal(to_utc(datetime.fromisoformat(at))), literal(str(last_id)))
        except (TypeError, ValueError, OverflowError) as exc:
            error = FieldError(field="query.cursor", message="Invalid cursor")
            raise ProblemError("validation_failed", errors=[error]) from exc
        key = tuple_(column, TicketRow.id)
        conditions.append(key < after if descending else key > after)
    found = await tickets(session, conditions, sort, page.limit + 1)
    if len(found) <= page.limit:
        return found, None
    found = found[: page.limit]
    last = found[-1][0]
    return found, encode_cursor(iso_z(getattr(last, column.key)), last.id)


async def lock_ticket(session: AsyncSession, ticket_id: str) -> TicketRow | None:
    """Held until the transaction ends, so two people cannot both make the same change."""
    query = select(TicketRow).where(TicketRow.id == ticket_id).with_for_update()
    return (await session.execute(query, execution_options={"populate_existing": True})).scalar_one_or_none()


async def next_number(session: AsyncSession) -> str:
    return f"OD-{await session.scalar(ticket_number_seq.next_value())}"


async def linked(session: AsyncSession, ticket_id: str) -> list[Found]:
    ticket = aliased(TicketRow)
    ids = select(TicketRow.id).join(ticket, linked_to(ticket, TicketRow)).where(ticket.id == ticket_id)
    return await tickets(session, [TicketRow.id.in_(ids)])


async def duplicates(session: AsyncSession, ticket_id: str) -> dict[str, float]:
    """The similarity of each probable duplicate, by ticket id."""
    query = select(DuplicateRow.other_id, DuplicateRow.score).where(DuplicateRow.ticket_id == ticket_id)
    return {row.other_id: row.score for row in (await session.execute(query)).all()}


async def entries[R: (MessageRow, TimelineRow)](
    session: AsyncSession, model: type[R], where: Sequence[Condition], page: PageParams
) -> tuple[Sequence[R], str | None]:
    """Messages or timeline events, oldest first."""
    conditions = list(where)
    if page.cursor:
        after = decode_cursor(page.cursor, 1)[0]
        if not isinstance(after, int):
            raise ProblemError("validation_failed", errors=[FieldError(field="query.cursor", message="Invalid cursor")])
        conditions.append(model.seq > after)
    query = select(model).where(*conditions).order_by(model.seq).limit(page.limit + 1)
    found = (await session.execute(query)).scalars().all()
    if len(found) <= page.limit:
        return found, None
    return found[: page.limit], encode_cursor(found[page.limit - 1].seq)
