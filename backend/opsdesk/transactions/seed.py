"""Writes this module's own section of a scenario (contract §16.5)."""

from sqlalchemy import delete, select

from opsdesk.cases import public as cases
from opsdesk.core import tenancy
from opsdesk.core.money import Money
from opsdesk.core.scenario import Scenario, SeedContext
from opsdesk.core.types import ActorRef
from opsdesk.transactions import ledger, rules
from opsdesk.transactions.models import ApprovalRequestRow, ConsentRow, OperationAttemptRow, OperationRow, QuoteRow
from opsdesk.transactions.schemas import LedgerCondition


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
    """The approval depends on ticket enrichment, so the loader prepares it after Cases commits."""


async def prepare_approval(scenario: Scenario) -> None:
    """Rehearse a synthetic agency decision through the normal ledger, stopping before manager approval."""
    example = scenario.sections.get("transactions", {}).get("approval_example")
    if scenario.name != "flagship" or example != {"ticket_id": "tkt_10890", "booking_ref": "TBOH-460000"}:
        return
    requester = next(user for user in scenario.users if user.id == "usr_wei_mrl")
    if requester.role != "agency_user" or requester.agency_id != "agy_mrl":
        raise ValueError("The approval example needs the synthetic Merlion Path requester.")
    principal = tenancy.Principal(
        user_id=requester.id, role=requester.role, agency_id=requester.agency_id, display_name=requester.display_name
    )
    actor = ActorRef.from_principal(principal)
    with tenancy.use(principal):
        async with cases.transaction():
            quote = await ledger.quote("cancel_booking", example["booking_ref"], [], {}, actor)
            if quote.breakdown.charge != Money.zero() or quote.breakdown.refund != Money.rupees(60000):
                raise ValueError("The example requires a full INR 60,000 refund.")
            if not rules.needs_approval(quote):
                return
            op = await ledger.open_operation(quote.id, example["ticket_id"], None, actor)
            await ledger.record_consent(
                op.id,
                quote.quote_hash,
                "approved",
                [LedgerCondition(type="max_charge", value=Money.zero())],
                actor,
                "assistant_message",
                evidence_message_id="msg_10890_0",
            )
