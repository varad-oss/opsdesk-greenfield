"""Read a scoped hotel inventory without per-booking queries."""

from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.core import db
from opsdesk.core.errors import not_found
from opsdesk.core.money import Money
from opsdesk.core.time import now
from opsdesk.core.types import SourceRef
from opsdesk.travel import models as m
from opsdesk.travel.schemas import (
    Advisory,
    Booking,
    BookingItem,
    Disruption,
    FlightStatus,
    Payment,
    PolicyTerms,
    Refund,
    Traveller,
)


async def inventory(session: AsyncSession, ref: str | None = None) -> list[Booking]:
    query = select(m.BookingRow).order_by(m.BookingRow.booking_ref)
    if ref:
        query = query.where(m.BookingRow.booking_ref == ref)
    records = (await session.scalars(query)).all()
    if not records:
        return []
    refs = [r.booking_ref for r in records]
    items: dict[str, list[BookingItem]] = defaultdict(list)
    travellers: dict[str, list[Traveller]] = defaultdict(list)
    iq = select(m.BookingItemRow).where(m.BookingItemRow.booking_ref.in_(refs)).order_by(m.BookingItemRow.id)
    for i in await session.scalars(iq):
        items[i.booking_ref].append(
            BookingItem(id=i.id, supplier_id=i.supplier_id, status=i.status, check_in_at=i.check_in_at, **i.details)
        )
    tq = select(m.TravellerRow).where(m.TravellerRow.booking_ref.in_(refs)).order_by(m.TravellerRow.id)
    for t in await session.scalars(tq):
        travellers[t.booking_ref].append(Traveller(id=t.id, full_name=t.full_name, **t.details))
    return [
        Booking.model_validate(
            {
                "id": r.id,
                "agency_id": r.agency_id,
                "booking_ref": r.booking_ref,
                "lead_traveller": r.lead_traveller,
                "status": r.status,
                "total": Money(amount_minor=r.total),
                "paid": Money(amount_minor=r.paid),
                "created_at": r.created_at,
                "agency_notes": r.agency_notes,
                "items": items[r.booking_ref],
                "travellers": travellers[r.booking_ref],
            }
        )
        for r in records
    ]


async def terms(session: AsyncSession, item_id: str) -> PolicyTerms | None:
    row = await session.scalar(select(m.CancellationPolicyRow).filter_by(booking_item_id=item_id))
    return PolicyTerms.model_validate(row, from_attributes=True) if row else None


async def payments(ref: str) -> list[Payment]:
    async with db.session() as session:
        rows = await session.scalars(select(m.PaymentRow).filter_by(booking_ref=ref).order_by(m.PaymentRow.at))
        return [
            Payment.model_validate(
                {
                    "id": r.id,
                    "booking_ref": ref,
                    "amount": Money(amount_minor=r.amount),
                    "method": r.method,
                    "status": r.status,
                    "at": r.at,
                }
            )
            for r in rows
        ]


async def refunds(booking_ref: str | None, refund_ref: str | None) -> list[Refund]:
    query = select(m.RefundRow).order_by(m.RefundRow.id)
    if booking_ref is not None:
        query = query.filter_by(booking_ref=booking_ref)
    if refund_ref is not None:
        query = query.filter_by(refund_ref=refund_ref)
    async with db.session() as session:
        rows = await session.scalars(query)
        return [
            Refund.model_validate(
                {
                    "id": r.id,
                    "booking_ref": r.booking_ref,
                    "refund_ref": r.refund_ref,
                    "operation_id": r.operation_id,
                    "amount": Money(amount_minor=r.amount),
                    "destination": r.destination,
                    "status": r.status,
                    "expected_by": r.expected_by,
                    "history": r.history,
                    "source": SourceRef(kind="booking_system", ref=r.refund_ref, label="Refund record", as_of=now()),
                }
            )
            for r in rows
        ]


async def flight_status(carrier: str, number: str, day: date) -> FlightStatus:
    async with db.session() as session:
        row = await session.scalar(
            select(m.FlightStatusRow).filter_by(carrier=carrier.upper(), number=number, date=day)
        )
        if not row:
            raise not_found("flight")
        return FlightStatus.model_validate(row.details)


async def advisories() -> list[Advisory]:
    async with db.session() as session:
        return [Advisory.model_validate(r.details) for r in await session.scalars(select(m.AdvisoryRow))]


async def disruptions() -> list[Disruption]:
    async with db.session() as session:
        at = now()
        query = (
            select(m.DisruptionRow)
            .where(
                m.DisruptionRow.active_key.is_not(None),
                m.DisruptionRow.window_from <= at,
                m.DisruptionRow.window_to > at,
            )
            .order_by(m.DisruptionRow.created_at.desc(), m.DisruptionRow.id)
        )
        return [Disruption.model_validate(r.details) for r in await session.scalars(query)]
