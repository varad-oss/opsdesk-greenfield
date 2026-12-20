"""Persist only the records named by a scenario. Keep unrelated bookings intact."""

from typing import Any

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert

from opsdesk.core import db, tenancy
from opsdesk.core.scenario import Scenario, SeedContext
from opsdesk.travel import models as m
from opsdesk.travel.disruptions import refresh
from opsdesk.travel.schemas import TravelSection


async def reset_bookings(ctx: SeedContext, refs: list[str]) -> None:
    """The historic fixture refund is inserted again during seed."""
    await ctx.session.execute(delete(m.RefundRow).where(m.RefundRow.booking_ref.in_(refs)))


async def seed(ctx: SeedContext, scenario: Scenario) -> None:
    if "travel" not in scenario.sections:
        return
    data = TravelSection.model_validate(scenario.sections["travel"])
    agencies = {b.booking_ref: b.agency_id for b in data.bookings}
    items = {i.id: b.agency_id for b in data.bookings for i in b.items}

    async def save(table: type[Any], **values: Any) -> None:
        row = insert(table).values(**values, updated_at=ctx.now)
        changes = {key: row.excluded[key] for key in values if key != "id"}
        await ctx.session.execute(
            row.on_conflict_do_update(index_elements=["id"], set_=changes | {"updated_at": ctx.now})
        )

    for b in data.bookings:
        await save(
            m.BookingRow,
            pending_operation_id=None,
            last_operation_id=None,
            external_ref=None,
            **b.model_dump(exclude={"travellers", "items", "total", "paid"}),
            total=b.total.amount_minor,
            paid=b.paid.amount_minor,
        )
        parent = dict(agency_id=b.agency_id, booking_ref=b.booking_ref, created_at=b.created_at)
        for item in b.items:
            keys = {"id", "supplier_id", "status", "check_in_at"}
            await save(
                m.BookingItemRow,
                **parent,
                **item.model_dump(include=keys),
                details=item.model_dump(mode="json", exclude=keys),
            )
        for traveller in b.travellers:
            await save(
                m.TravellerRow,
                **parent,
                id=traveller.id,
                full_name=traveller.full_name,
                details=traveller.model_dump(mode="json", exclude={"id", "full_name"}),
            )
    for policy in data.policies:
        await save(m.CancellationPolicyRow, agency_id=items[policy.booking_item_id], **policy.model_dump(mode="json"))
    for pay in data.payments:
        await save(
            m.PaymentRow,
            agency_id=agencies[pay.booking_ref],
            **pay.model_dump(exclude={"amount"}),
            amount=pay.amount.amount_minor,
            created_at=pay.at,
        )
    for refund in data.refunds:
        await save(
            m.RefundRow,
            agency_id=agencies[refund.booking_ref],
            **refund.model_dump(exclude={"amount", "source", "history"}),
            amount=refund.amount.amount_minor,
            history=[event.model_dump(mode="json") for event in refund.history],
            created_at=refund.history[0].at,
        )
    for flight in data.flights:
        # Stable scenario key moves the date on reset without leaving yesterday's cancellation behind.
        await save(
            m.FlightStatusRow,
            id=flight.source.ref,
            carrier=flight.carrier,
            number=flight.number,
            date=flight.date,
            details=flight.model_dump(mode="json"),
        )
    for advisory in data.advisories:
        await save(
            m.AdvisoryRow,
            id=advisory.id,
            region=advisory.region,
            valid_from=advisory.valid_from,
            valid_to=advisory.valid_to,
            details=advisory.model_dump(mode="json"),
        )

    # The demo is usable immediately, including with background loops disabled.
    with tenancy.use(tenancy.system_principal()):
        await db.apply_tenant_settings(ctx.session)
        await refresh(ctx.session, ctx.now)
        await ctx.session.flush()
    await db.apply_tenant_settings(ctx.session)
