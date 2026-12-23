"""Travel facade for case enrichment and authenticated booking lookups."""

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.core import db, tenancy
from opsdesk.core.config import get_settings
from opsdesk.core.errors import not_found
from opsdesk.core.time import now
from opsdesk.knowledge.public import same_rate_enabled
from opsdesk.travel import policy, repository
from opsdesk.travel.alternatives import offers
from opsdesk.travel.flagship import flagship_travel
from opsdesk.travel.models import FlightStatusRow
from opsdesk.travel.policy import charge
from opsdesk.travel.provider import check_receipt as check_receipt
from opsdesk.travel.provider import confirm_change as confirm_change
from opsdesk.travel.provider import locked_snapshot as locked_snapshot
from opsdesk.travel.provider import reserve_change as reserve_change
from opsdesk.travel.schemas import (
    Advisory,
    Alternative,
    Booking,
    CancellationPolicy,
    FlightStatus,
    OperationSummary,
    Payment,
    PolicyTerms,
    Refund,
)
from opsdesk.travel.schemas import BookingSnapshot as BookingSnapshot
from opsdesk.travel.schemas import SupplierStay as SupplierStay

cancellation_charge = charge


def visible(b: Booking) -> bool:
    ctx = tenancy.current()
    return ctx.is_staff or (ctx.principal.role in ("agency_user", "system") and ctx.agency_id == b.agency_id)


def snapshot(b: Booking, terms: PolicyTerms | None, item_id: str | None = None) -> BookingSnapshot:
    item = next((i for i in b.items if i.hotel and item_id in (None, i.id)), None)
    cancellation = policy.evaluate(terms, item, booked_at=b.created_at) if terms and item else None
    return BookingSnapshot(**b.model_dump(), policy=cancellation)


async def _bootstrap(session: AsyncSession) -> bool:
    """Support isolated dev and test fixtures that create tickets before seeding travel.
    The global flight feed marks the committed scenario even for an agency with zero bookings."""
    if get_settings().env not in ("test", "dev"):
        return False
    return await session.scalar(select(FlightStatusRow.id).where(FlightStatusRow.id == "SI421")) is None


async def _read(booking_ref: str, item_id: str | None = None) -> BookingSnapshot:
    if not booking_ref:
        raise not_found("booking")
    async with db.session() as session:
        records = await repository.inventory(session, booking_ref)
        if records and visible(records[0]):
            b = records[0]
            item = next((i for i in b.items if i.hotel and item_id in (None, i.id)), None)
            from opsdesk.transactions.public import open_for_booking

            result = snapshot(b, await repository.terms(session, item.id) if item else None, item_id)
            result.open_operations = [
                OperationSummary(
                    id=op.id,
                    type=op.type,
                    state=op.state,
                    charge=op.quote.breakdown.charge,
                    external_ref=op.external_ref,
                )
                for op in await open_for_booking(session, b.booking_ref)
            ]
            return result
        if await _bootstrap(session):
            data = flagship_travel(now())
            for candidate in data.bookings:
                if candidate.booking_ref == booking_ref and visible(candidate):
                    terms = next((p for p in data.policies if p.booking_item_id == candidate.items[0].id), None)
                    return snapshot(candidate, terms, item_id)
    raise not_found("booking")


async def get_booking(booking_ref: str) -> BookingSnapshot:
    return await _read(booking_ref)


async def get_policy(booking_ref: str, item_id: str | None = None) -> CancellationPolicy:
    result = (await _read(booking_ref, item_id)).policy
    if result is None:
        raise not_found("policy")
    return result


def matches(
    b: Booking,
    q: str | None = None,
    traveller: str | None = None,
    check_in_from: date | None = None,
    check_in_to: date | None = None,
    destination: str | None = None,
) -> bool:
    names = [t.full_name.casefold() for t in b.travellers]
    places = [i.hotel.city.casefold() for i in b.items if i.hotel]
    places.extend(i.flight.destination.casefold() for i in b.items if i.flight)
    if q and not any(q.casefold() in s for s in [b.booking_ref.casefold(), *names, *places]):
        return False
    if traveller and not any(traveller.casefold() in s for s in names):
        return False
    if destination and not any(destination.casefold() in s for s in places):
        return False
    return not (check_in_from or check_in_to) or any(
        i.check_in
        and (not check_in_from or check_in_from <= i.check_in)
        and (not check_in_to or i.check_in <= check_in_to)
        for i in b.items
    )


async def search_bookings(
    q: str | None = None,
    traveller: str | None = None,
    check_in_from: date | None = None,
    check_in_to: date | None = None,
    destination: str | None = None,
) -> list[Booking]:
    async with db.session() as session:
        records = await repository.inventory(session)
        if not records and await _bootstrap(session):
            records = flagship_travel(now()).bookings
        return [b for b in records if visible(b) and matches(b, q, traveller, check_in_from, check_in_to, destination)]


async def supplier_stays() -> list[SupplierStay]:
    """The hotel's own stays, earliest check-in first. Row-level security already limits what a hotel reads; the
    supplier check here keeps a mixed booking's other items out as well."""
    ctx = tenancy.current()
    if ctx.principal.role != "supplier" or not ctx.supplier_id:
        return []
    async with db.session() as session:
        records = await repository.inventory(session)
    stays = [
        SupplierStay(
            booking_ref=b.booking_ref,
            item_id=item.id,
            status=item.status,
            hotel=item.hotel.name,
            city=item.hotel.city,
            room_type=item.hotel.room_type,
            board=item.hotel.board,
            check_in=item.check_in,
            check_out=item.check_out,
            nights=item.hotel.nights,
            lead_guest=b.lead_traveller,
            guests=[t.full_name for t in b.travellers],
        )
        for b in records
        for item in b.items
        if item.supplier_id == ctx.supplier_id and item.hotel and item.check_in and item.check_out
    ]
    return sorted(stays, key=lambda stay: (stay.check_in, stay.booking_ref))


async def get_payments(booking_ref: str) -> list[Payment]:
    await get_booking(booking_ref)
    return await repository.payments(booking_ref)


async def get_refunds(booking_ref: str | None = None, refund_ref: str | None = None) -> list[Refund]:
    if booking_ref is not None:
        await get_booking(booking_ref)
    results = await repository.refunds(booking_ref, refund_ref)
    if refund_ref is not None and not results:
        raise not_found("refund")
    return results


async def get_flight_status(carrier: str, number: str, date: date) -> FlightStatus:
    tenancy.current()
    return await repository.flight_status(carrier, number, date)


async def get_advisories(
    region: str | None = None, airport: str | None = None, from_: datetime | None = None, to: datetime | None = None
) -> list[Advisory]:
    tenancy.current()
    return [
        a
        for a in await repository.advisories()
        if (not region or a.region == region)
        and (not airport or airport.upper() in a.airports)
        and (not from_ or a.valid_to >= from_)
        and (not to or a.valid_from <= to)
    ]


async def find_alternatives(
    booking_ref: str, kind: str = "date_change", check_in: date | None = None, nights: int | None = None
) -> list[Alternative]:
    b = await get_booking(booking_ref)
    same_rate = False
    if kind == "date_change":
        async with db.session() as session:
            same_rate = await same_rate_enabled(session)
    return offers(b, kind, check_in, nights, now(), same_rate=same_rate)
