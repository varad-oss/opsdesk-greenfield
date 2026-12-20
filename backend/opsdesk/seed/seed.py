"""Invoke the per-module seed hooks. Only owners write to their schemas."""

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from opsdesk.cases.seed import seed as cases
from opsdesk.core.config import get_settings
from opsdesk.core.scenario import Scenario, SeedContext
from opsdesk.documents.seed import seed as documents
from opsdesk.iam.seed import seed as iam
from opsdesk.insights.seed import seed as insights
from opsdesk.knowledge.seed import seed as knowledge
from opsdesk.platform.seed import seed as platform
from opsdesk.routing.seed import seed as routing
from opsdesk.sla.seed import seed as sla
from opsdesk.supply.seed import reset_bookings as reset_supply
from opsdesk.supply.seed import seed as supply
from opsdesk.transactions.seed import prepare_approval
from opsdesk.transactions.seed import reset_bookings as reset_transactions
from opsdesk.transactions.seed import seed as transactions
from opsdesk.travel.seed import reset_bookings as reset_travel
from opsdesk.travel.seed import seed as travel


async def seed(ctx: SeedContext, scenario: Scenario) -> None:
    for write in (platform, iam, travel, supply, knowledge, documents, transactions):
        await write(ctx, scenario)


async def load(scenario: Scenario, *, reset: bool = False) -> dict[str, int]:
    engine = create_async_engine(get_settings().database_admin_url, poolclass=NullPool)
    try:
        async with AsyncSession(engine) as session:
            ctx = SeedContext(session=session, now=scenario.t0)
            async with session.begin():
                if reset:
                    refs = [b["booking_ref"] for b in scenario.sections["travel"]["bookings"]]
                    tickets = [t["id"] for t in scenario.sections["cases"]["tickets"]]
                    await reset_transactions(ctx, refs)
                    await reset_travel(ctx, refs)
                    await reset_supply(ctx, refs, tickets)
                await seed(ctx, scenario)
            # Ticket enrichment reads travel through the app role on a separate connection.
            async with session.begin():
                for write in (cases, routing, sla, insights):
                    await write(ctx, scenario)
            # Only explicit demo refreshes start a new approval. Non-reset fixture loads
            # must never manufacture consent over existing operations.
            if reset:
                await prepare_approval(scenario)
    finally:
        await engine.dispose()
    return {
        "agencies": len(scenario.agencies),
        "users": len(scenario.users),
        "bookings": len(scenario.sections["travel"]["bookings"]),
        "tickets": len(scenario.sections["cases"]["tickets"]),
    }
