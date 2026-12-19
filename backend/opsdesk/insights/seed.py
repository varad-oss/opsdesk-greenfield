"""Starts a demo from the standard themes, without links or the job's choices (contract §16.5).

The four themes come with the migration. The labels on a scenario's tickets can name others.
"""

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert

from opsdesk.cases.public import theme_id
from opsdesk.core.scenario import Scenario, SeedContext
from opsdesk.insights.models import ProductLinkRow, ThemeRow, TicketThemeRow


async def seed(ctx: SeedContext, scenario: Scenario) -> None:
    await ctx.session.execute(delete(ProductLinkRow))
    await ctx.session.execute(delete(TicketThemeRow))
    await ctx.session.execute(delete(ThemeRow).where(ThemeRow.created_by == "ai"))
    tickets = scenario.sections.get("cases", {}).get("tickets", [])
    for label in sorted({label for ticket in tickets for label in ticket.get("theme_labels", [])}):
        row = {"id": theme_id(label), "label": label, "description": "", "created_by": "human"}
        await ctx.session.execute(insert(ThemeRow).values(row).on_conflict_do_nothing())
