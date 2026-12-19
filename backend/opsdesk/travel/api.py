"""Read-only booking and travel feeds."""

from datetime import date as Day
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from opsdesk.core.deps import current_principal, require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES
from opsdesk.core.pagination import Page, PageParams, paginate
from opsdesk.core.tenancy import STAFF_ROLES
from opsdesk.core.time import UtcDatetime
from opsdesk.travel import public, repository
from opsdesk.travel.schemas import (
    Advisory,
    Alternative,
    Booking,
    BookingSnapshot,
    CancellationPolicy,
    Disruption,
    FlightStatus,
    Payment,
    Refund,
)

router = APIRouter(
    prefix="/travel", tags=["travel"], responses=PROBLEM_RESPONSES, dependencies=[Depends(current_principal)]
)
scoped = [Depends(require_roles(*STAFF_ROLES, "agency_user"))]


class BookingQuery(PageParams):
    q: str | None = None
    traveller: str | None = None
    check_in_from: Day | None = None
    check_in_to: Day | None = None
    destination: str | None = None


@router.get("/bookings", dependencies=scoped)
async def bookings(filters: Annotated[BookingQuery, Query()]) -> Page[Booking]:
    items = await public.search_bookings(**filters.model_dump(exclude={"limit", "cursor"}))
    return paginate(items, filters)


@router.get("/bookings/{booking_ref}", dependencies=scoped)
async def booking(booking_ref: str) -> BookingSnapshot:
    return await public.get_booking(booking_ref)


@router.get("/bookings/{booking_ref}/policy", dependencies=scoped)
async def policy(booking_ref: str, item_id: str | None = None) -> CancellationPolicy:
    return await public.get_policy(booking_ref, item_id)


@router.get("/bookings/{booking_ref}/payments", dependencies=scoped)
async def payments(booking_ref: str) -> list[Payment]:
    return await public.get_payments(booking_ref)


@router.get("/refunds", dependencies=scoped)
async def refunds(booking_ref: str | None = None, refund_ref: str | None = None) -> list[Refund]:
    return await public.get_refunds(booking_ref, refund_ref)


@router.get("/bookings/{booking_ref}/alternatives", dependencies=scoped)
async def alternatives(
    booking_ref: str,
    kind: Literal["date_change", "alternative_hotel"] = "date_change",
    check_in: Day | None = None,
    nights: Annotated[int | None, Query(gt=0)] = None,
) -> list[Alternative]:
    return await public.find_alternatives(booking_ref, kind, check_in, nights)


@router.get("/flights/{carrier}/{number}/status")
async def flight_status(carrier: str, number: str, date: Day) -> FlightStatus:
    return await public.get_flight_status(carrier, number, date)


@router.get("/advisories")
async def advisories(
    region: str | None = None,
    airport: str | None = None,
    from_: Annotated[UtcDatetime | None, Query(alias="from")] = None,
    to: UtcDatetime | None = None,
) -> list[Advisory]:
    return await public.get_advisories(region, airport, from_, to)


@router.get("/disruptions", dependencies=[Depends(require_roles(*STAFF_ROLES))])
async def disruptions() -> list[Disruption]:
    return await repository.disruptions()
