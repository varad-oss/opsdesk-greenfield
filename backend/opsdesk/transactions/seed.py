"""Writes this module's own section of a scenario (contract §16.5)."""

from sqlalchemy import delete, select

from opsdesk.core.scenario import Scenario, SeedContext
from opsdesk.transactions.models import ApprovalRequestRow, ConsentRow, OperationAttemptRow, OperationRow, QuoteRow


async def reset_bookings(ctx: SeedContext, refs: list[str]) -> None:
    """Remove only the named synthetic booking histories, using the demo owner session."""
    ops = select(OperationRow.id).where(OperationRow.booking_ref.in_(refs))
    # A submitted confirmation holds the operation lock until it finishes.
    await ctx.session.execute(ops.order_by(OperationRow.id).with_for_update())
    for model in (ApprovalRequestRow, ConsentRow, OperationAttemptRow):
        await ctx.session.execute(delete(model).where(model.operation_id.in_(ops)))
    await ctx.session.execute(delete(OperationRow).where(OperationRow.booking_ref.in_(refs)))
    await ctx.session.execute(delete(QuoteRow).where(QuoteRow.booking_ref.in_(refs)))


async def seed(ctx: SeedContext, scenario: Scenario) -> None:
    """Nothing to write yet."""
