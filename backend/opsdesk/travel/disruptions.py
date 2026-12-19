"""Match active airport disruptions to confirmed stays and flight segments."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.core import db, tenancy
from opsdesk.core.errors import ProblemError
from opsdesk.core.events import publish
from opsdesk.core.ids import new_id
from opsdesk.core.types import ActorRef, SourceRef
from opsdesk.travel import models as m
from opsdesk.travel.events import DisruptionDetected
from opsdesk.travel.schemas import AdvisoryRecord, Disruption, FlightRecord

WINDOW = timedelta(hours=6)
# Explicit service areas for the synthetic hotels. No inference from free-text notes.
HOTEL_AIRPORTS = {
    ("Dubai", "Asia/Dubai"): {"DXB", "DWC"},
    ("Singapore", "Asia/Singapore"): {"SIN"},
    ("Phuket", "Asia/Bangkok"): {"HKT"},
}
type Service = tuple[str, str, date]


@dataclass(frozen=True)
class Signal:
    key: str
    kind: Literal["flight_cancellations", "airspace_closure", "weather", "strike"]
    airports: list[str]
    start: datetime
    end: datetime
    sources: list[SourceRef]
    services: frozenset[Service] = frozenset()


def airports(values: list[str]) -> list[str]:
    return sorted({code.strip().upper() for code in values if code.strip()})


def signals(advisories: list[AdvisoryRecord], flights: list[FlightRecord], at: datetime) -> list[Signal]:
    found = []
    for advisory in advisories:
        codes = airports(advisory.airports)
        if codes and advisory.severity == "critical" and advisory.valid_from <= at < advisory.valid_to:
            found.append(
                Signal(
                    "advisory:" + advisory.id,
                    advisory.kind,
                    codes,
                    advisory.valid_from,
                    advisory.valid_to,
                    [advisory.source],
                )
            )

    by_airport: dict[str, dict[Service, FlightRecord]] = defaultdict(dict)
    for flight in flights:
        if flight.status != "cancelled" or not at - WINDOW < flight.updated_at <= at:
            continue
        for code in airports(flight.airports):
            by_airport[code][(flight.carrier.upper(), flight.number, flight.date)] = flight
    for code, services in sorted(by_airport.items()):
        if len(services) < 3:
            continue
        reports = sorted(services.values(), key=lambda f: (f.updated_at, f.source.ref))
        # The threshold stops holding six hours after the third most recent cancellation.
        found.append(
            Signal(
                "cancellations:" + code,
                "flight_cancellations",
                [code],
                reports[0].updated_at,
                reports[-3].updated_at + WINDOW,
                [f.source for f in reports],
                frozenset(services),
            )
        )
    return found


@dataclass(frozen=True)
class Leg:
    booking_ref: str
    airports: set[str]
    at: datetime
    service: Service | None = None
    check_in: date | None = None

    def affected(self, signal: Signal) -> bool:
        if self.airports.isdisjoint(signal.airports):
            return False
        if not signal.services:
            return signal.start <= self.at < signal.end
        if self.service:
            return self.service in signal.services
        return any(self.check_in == day for _, _, day in signal.services)


async def _legs(session: AsyncSession, agency_id: str) -> list[Leg]:
    from opsdesk.travel.schemas import Flight

    b, i = m.BookingRow, m.BookingItemRow
    stmt = (
        select(
            i.booking_ref,
            i.check_in_at,
            i.details["hotel"]["city"].astext,
            i.details["hotel"]["timezone"].astext,
            i.details["check_in"].astext,
            i.details["flight"],
        )
        .join(b, b.booking_ref == i.booking_ref)
        .where(i.agency_id == agency_id, b.agency_id == agency_id, b.status == "confirmed", i.status == "confirmed")
    )
    legs = []
    for ref, at, city, zone, day, raw in await session.execute(stmt):
        if raw:
            flight = Flight.model_validate(raw)
            legs.append(
                Leg(
                    ref,
                    {flight.origin.upper(), flight.destination.upper()},
                    flight.departure_at,
                    service=(flight.carrier.upper(), flight.number, flight.departure_at.date()),
                )
            )
        elif at and day and (city, zone) in HOTEL_AIRPORTS:
            legs.append(Leg(ref, HOTEL_AIRPORTS[city, zone], at, check_in=date.fromisoformat(day)))
    return legs


async def _impact(session: AsyncSession, active: list[Signal]) -> dict[str, set[str]]:
    affected: dict[str, set[str]] = defaultdict(set)
    if not active:
        return affected
    agencies = (await session.scalars(text("SELECT agency_id FROM travel.booked_agencies()"))).all()
    for agency in agencies:
        with tenancy.use(tenancy.system_principal(agency)):
            await db.apply_tenant_settings(session)
            for leg in await _legs(session, agency):
                for signal in active:
                    if leg.affected(signal):
                        affected[signal.key].add(leg.booking_ref)
    await db.apply_tenant_settings(session)
    return affected


async def refresh(session: AsyncSession, at: datetime) -> None:
    """Reconcile the active set under one transaction lock, including the outbox writes."""
    principal = tenancy.current().principal
    if principal.role != "system" or principal.agency_id is not None:
        raise ProblemError("forbidden")
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('travel.disruptions',0))"))
    advisories = await session.scalars(
        select(m.AdvisoryRow.details).where(m.AdvisoryRow.valid_from <= at, m.AdvisoryRow.valid_to > at)
    )
    flights = await session.scalars(
        select(m.FlightStatusRow.details).where(m.FlightStatusRow.details["status"].astext == "cancelled")
    )
    active = signals(
        [AdvisoryRecord.model_validate(a) for a in advisories], [FlightRecord.model_validate(f) for f in flights], at
    )
    affected = await _impact(session, active)
    existing = {
        row.active_key: row
        for row in await session.scalars(select(m.DisruptionRow).where(m.DisruptionRow.active_key.is_not(None)))
    }
    for signal in active:
        row = existing.pop(signal.key, None)
        if row and (row.window_to <= signal.start or row.window_from >= signal.end or row.kind != signal.kind):
            row.active_key = None
            await session.flush()
            row = None
        is_new = row is None
        if row is None:
            row = m.DisruptionRow(id=new_id("dsr"), active_key=signal.key, kind=signal.kind, created_at=at)
            session.add(row)
        alert = Disruption(
            id=row.id,
            kind=signal.kind,
            airports=signal.airports,
            window_from=signal.start,
            window_to=signal.end,
            detected_at=row.created_at,
            affected_booking_refs=sorted(affected[signal.key]),
            source_refs=signal.sources,
        )
        row.window_from = signal.start
        row.window_to = signal.end
        row.details = alert.model_dump(mode="json")
        if is_new:
            event = DisruptionDetected(
                disruption_id=row.id,
                kind=signal.kind,
                airports=signal.airports,
                affected_count=len(alert.affected_booking_refs),
            )
            await publish(session, event.event_type, row.id, None, ActorRef.from_principal(principal), event)
    # A withdrawn advisory or corrected flight report should disappear on the next scan.
    for row in existing.values():
        row.active_key = None
