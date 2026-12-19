"""Themes: which tickets belong together, how often a theme came up this week, and the product work behind it."""

from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from opsdesk.ai import public as ai
from opsdesk.cases import public as cases
from opsdesk.core import db, tenancy
from opsdesk.core.errors import not_found
from opsdesk.core.events import publish
from opsdesk.core.pagination import Page, PageParams
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef
from opsdesk.insights.events import ThemesRecomputed
from opsdesk.insights.models import ProductLinkRow, ThemeRow, TicketThemeRow
from opsdesk.insights.public import ProductLink, ProductSystem, Theme

WEEK = timedelta(days=7)
# The job looks at two weeks, because the trend compares this week with the one before.
WINDOW = 2 * WEEK
BATCH = PageParams(limit=200)


async def top_themes() -> list[Theme]:
    """Themes that came up in the last seven days, the most frequent first."""
    activity = [a for a in await cases.theme_activity(now() - WEEK, WEEK) if a.tickets]
    async with db.session() as session:
        themes = {row.id: row for row in await session.scalars(select(ThemeRow))}
        links = {row.theme_id: row for row in await session.scalars(select(ProductLinkRow))}
    found = [
        Theme(
            id=theme.id,
            label=theme.label,
            description=theme.description,
            created_by="ai" if theme.created_by == "ai" else "human",
            ticket_count_7d=a.tickets,
            trend="up" if a.tickets > a.tickets_before else "down" if a.tickets < a.tickets_before else "flat",
            sample_ticket_ids=a.latest_ticket_ids,
            product_link=ProductLink.model_validate(links[theme.id]) if theme.id in links else None,
        )
        for a in activity
        if (theme := themes.get(a.theme_id))
    ]
    return sorted(found, key=lambda theme: (-theme.ticket_count_7d, theme.label))


async def _must_exist(theme_id: str) -> None:
    async with db.session() as session:
        if await session.get(ThemeRow, theme_id) is None:
            raise not_found("theme")


async def theme_tickets(theme_id: str, page: PageParams) -> Page[cases.Ticket]:
    """The tickets behind ticket_count_7d."""
    await _must_exist(theme_id)
    return await cases.tickets_since(now() - WEEK, page, theme_id)


async def link_product(theme_id: str, system: ProductSystem, key_or_url: str, actor: ActorRef) -> ProductLink:
    """One link per theme: a new one replaces the old one."""
    await _must_exist(theme_id)
    link = ProductLink(theme_id=theme_id, system=system, key_or_url=key_or_url, created_by=actor, created_at=now())
    values = link.model_dump()
    async with db.session() as session:
        await session.execute(
            insert(ProductLinkRow).values(values).on_conflict_do_update(index_elements=["theme_id"], set_=values)
        )
    return link


async def recompute() -> None:
    """Safe to run twice, or twice at once: both runs reach the same result."""
    since = now() - WINDOW
    for agency_id in await cases.agencies_with_tickets_since(since):
        with tenancy.use(tenancy.system_principal(agency_id)):
            cursor = None
            while True:
                page = await cases.tickets_since(since, BATCH.model_copy(update={"cursor": cursor}))
                await _sort_into_themes(agency_id, page.items)
                if not (cursor := page.next_cursor):
                    break
    actor = ActorRef.from_principal(tenancy.current().principal)
    async with db.session() as session:
        event = ThemesRecomputed(theme_ids=list(await session.scalars(select(ThemeRow.id).order_by(ThemeRow.id))))
        await publish(session, event.event_type, "themes", None, actor, event)


async def _sort_into_themes(agency_id: str, tickets: list[cases.Ticket]) -> None:
    ids = [ticket.id for ticket in tickets]
    async with db.session() as session:
        existing = [{"label": label} for label in await session.scalars(select(ThemeRow.label))]
        mine: dict[str, set[str]] = {}
        for row in await session.scalars(select(TicketThemeRow).where(TicketThemeRow.ticket_id.in_(ids))):
            mine.setdefault(row.ticket_id, set()).add(row.theme_id)
    open_to_me = {t.id: t for t in tickets if set(t.theme_ids) <= mine.get(t.id, set())}
    if not open_to_me:
        return
    items = [
        ai.ThemeItem(ticket_id=t.id, title=t.title, description=t.description, intent_code=t.intent_code)
        for t in open_to_me.values()
    ]
    # "Other" says only that nothing fits, which is no theme.
    chosen = [c for c in await ai.extract_themes(items, existing) if c.theme_label.casefold() != "other"]
    new = {cases.theme_id(c.theme_label): c.theme_label for c in chosen}
    rows = {(c.ticket_id, cases.theme_id(c.theme_label)): c.confidence for c in chosen if c.ticket_id in open_to_me}
    themes: dict[str, list[str]] = {ticket_id: [] for ticket_id in open_to_me}
    for ticket_id, theme_id in rows:
        themes[ticket_id].append(theme_id)
    at = now()
    # Together, or a theme of the job's own could later look like a person's choice.
    async with cases.transaction() as session:
        if new:
            values = [
                {"id": i, "label": label, "description": "", "created_by": "ai", "created_at": at}
                for i, label in sorted(new.items())
            ]
            await session.execute(insert(ThemeRow).values(values).on_conflict_do_nothing())
        await session.execute(delete(TicketThemeRow).where(TicketThemeRow.ticket_id.in_(open_to_me)))
        if rows:
            assigned = [
                {"ticket_id": t, "theme_id": i, "agency_id": agency_id, "confidence": confidence, "created_at": at}
                for (t, i), confidence in sorted(rows.items())
            ]
            await session.execute(insert(TicketThemeRow).values(assigned).on_conflict_do_nothing())
        await cases.set_themes({i: ids for i, ids in themes.items() if ids != open_to_me[i].theme_ids})
