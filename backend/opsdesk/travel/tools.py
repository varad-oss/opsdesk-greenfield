"""Agency-scoped travel reads. See the M3 contract note about M1's stand-in types."""

from collections.abc import Awaitable, Callable
from datetime import date as Day
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from opsdesk.core.tenancy import STAFF_ROLES, Role
from opsdesk.core.time import UtcDatetime
from opsdesk.core.tools import ToolContext, ToolOutput, ToolSpec, guarded
from opsdesk.core.types import SourceKind, SourceRef
from opsdesk.travel import public
from opsdesk.travel.schemas import (
    Advisory,
    Alternative,
    Booking,
    BookingSnapshot,
    CancellationPolicy,
    FlightStatus,
    Payment,
    Refund,
)

SCOPED: frozenset[Role] = STAFF_ROLES | {"agency_user", "system"}


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ByBooking(Request):
    booking_ref: str = Field(min_length=1)


class PolicyQuery(ByBooking):
    item_id: str | None = None


class Search(Request):
    query: str | None = None
    traveller_name: str | None = None
    city: str | None = None
    ref_partial: str | None = None
    check_in_from: Day | None = None
    check_in_to: Day | None = None


class SearchResult(BaseModel):
    bookings: list[Booking]


class RefundQuery(Request):
    booking_ref: str | None = None
    refund_ref: str | None = None


class Payments(BaseModel):
    payments: list[Payment]


class Refunds(BaseModel):
    refunds: list[Refund]


class FlightQuery(Request):
    carrier: str
    number: str
    date: Day


class AdvisoryQuery(Request):
    region: str | None = None
    airport: str | None = None
    from_: UtcDatetime | None = Field(None, alias="from")
    to: UtcDatetime | None = None


class Advisories(BaseModel):
    advisories: list[Advisory]


class OptionsQuery(ByBooking):
    check_in: Day | None = None
    nights: int | None = Field(None, gt=0)
    kind: Literal["date_change", "alternative_hotel"] = "date_change"


class Options(BaseModel):
    alternatives: list[Alternative]


def source(ctx: ToolContext, ref: str) -> SourceRef:
    return SourceRef(kind="booking_system", ref=ref, label="Booking record", as_of=ctx.now)


async def _booking(ctx: ToolContext, args: ByBooking) -> ToolOutput[BookingSnapshot]:
    booking = await public.get_booking(args.booking_ref)
    return ToolOutput(booking, f"{booking.booking_ref} is {booking.status}", [source(ctx, booking.booking_ref)])


async def _policy(ctx: ToolContext, args: PolicyQuery) -> ToolOutput[CancellationPolicy]:
    policy = await public.get_policy(args.booking_ref, args.item_id)
    return ToolOutput(policy, policy.tiers[policy.current_tier_index].label, [policy.source])


async def _search(ctx: ToolContext, args: Search) -> ToolOutput[SearchResult]:
    found = await public.search_bookings(
        args.query, args.traveller_name, args.check_in_from, args.check_in_to, args.city
    )
    if args.ref_partial:
        found = [b for b in found if args.ref_partial.casefold() in b.booking_ref.casefold()]
    return ToolOutput(
        SearchResult(bookings=found), f"{len(found)} matching bookings", [source(ctx, b.booking_ref) for b in found]
    )


async def _payments(ctx: ToolContext, args: ByBooking) -> ToolOutput[Payments]:
    rows = await public.get_payments(args.booking_ref)
    return ToolOutput(Payments(payments=rows), f"{len(rows)} payments", [source(ctx, r.id) for r in rows])


async def _refunds(ctx: ToolContext, args: RefundQuery) -> ToolOutput[Refunds]:
    rows = await public.get_refunds(args.booking_ref, args.refund_ref)
    return ToolOutput(Refunds(refunds=rows), f"{len(rows)} refunds", [r.source for r in rows])


async def _flight(ctx: ToolContext, args: FlightQuery) -> ToolOutput[FlightStatus]:
    flight = await public.get_flight_status(args.carrier, args.number, args.date)
    return ToolOutput(flight, f"{flight.carrier} {flight.number} is {flight.status}", [flight.source])


async def _advisories(ctx: ToolContext, args: AdvisoryQuery) -> ToolOutput[Advisories]:
    rows = await public.get_advisories(args.region, args.airport, args.from_, args.to)
    return ToolOutput(Advisories(advisories=rows), f"{len(rows)} advisories", [r.source for r in rows])


async def _options(ctx: ToolContext, args: OptionsQuery) -> ToolOutput[Options]:
    rows = await public.find_alternatives(args.booking_ref, args.kind, args.check_in, args.nights)
    return ToolOutput(Options(alternatives=rows), f"{len(rows)} alternatives", [r.source for r in rows])


def _read[I: BaseModel, T: BaseModel](
    name: str,
    description: str,
    request: type[I],
    response: type[T],
    action: Callable[[ToolContext, I], Awaitable[ToolOutput[T]]],
    kind: SourceKind = "booking_system",
) -> ToolSpec:
    roles: frozenset[Role] = SCOPED if kind == "booking_system" else SCOPED | {"supplier"}
    return ToolSpec(
        name="travel." + name,
        description=description,
        input_model=request,
        output_model=response,
        owner="M3",
        side_effect="read",
        allowed_roles=roles,
        idempotent=True,
        source_kind=kind,
        handler=guarded(roles, action),
    )


# The current M1 orchestration checks isinstance against its own incompatible stand-ins.
# M1-10/11 also use private flight, advisory and alternatives classes. Activate these reads together.
BOOKING_TOOLS = [
    _read("get_booking", "Read a booking snapshot by reference.", ByBooking, BookingSnapshot, _booking),
    _read("search_bookings", "Find bookings by traveller, reference, arrival or city.", Search, SearchResult, _search),
    _read("get_cancellation_policy", "Read cancellation tiers and deadline.", PolicyQuery, CancellationPolicy, _policy),
    _read("get_payments", "Read payments on a booking.", ByBooking, Payments, _payments),
    _read("get_refunds", "Read refund history and destination.", RefundQuery, Refunds, _refunds),
    _read(
        "get_flight_status",
        "Check a flight on its departure date.",
        FlightQuery,
        FlightStatus,
        _flight,
        "flight_status",
    ),
    _read(
        "get_advisories",
        "Find advisories for an airport or region.",
        AdvisoryQuery,
        Advisories,
        _advisories,
        "official_advisory",
    ),
    _read("find_alternatives", "Check availability for a different stay.", OptionsQuery, Options, _options),
]

TOOLS: list[ToolSpec] = BOOKING_TOOLS
