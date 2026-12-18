"""Hotel and deadline details a ticket copies from its booking (prompt §8.3)."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import structlog

from opsdesk.core.errors import FieldError, ProblemError
from opsdesk.core.time import now
from opsdesk.travel import public as travel

log = structlog.get_logger(__name__)


@dataclass(frozen=True)
class BookingDetails:
    region: str | None = None
    hotel_timezone: str | None = None
    check_in_at: datetime | None = None
    lcd_at: datetime | None = None
    lcd_local: str | None = None


# Stand-in for travel.public until M3-04, with facts from contract §16.2 and §16.3 only:
# region, time zone, check-in in days from now, hours before check-in when free cancellation ends.
_STAND_IN: dict[str, tuple[str, str, int, int | None]] = {
    "TBOH-418230": ("middle_east", "Asia/Dubai", 2, 72),
    "TBOH-415907": ("southeast_asia", "Asia/Bangkok", -5, None),
    "TBOH-421664": ("southeast_asia", "Asia/Singapore", 30, None),
    "TBOH-430115": ("middle_east", "Asia/Dubai", 0, None),
}


def stand_in(booking_ref: str) -> BookingDetails:
    if booking_ref not in _STAND_IN:
        return BookingDetails()
    region, timezone, days, free_until = _STAND_IN[booking_ref]
    day = now().astimezone(ZoneInfo(timezone)) + timedelta(days=days)
    check_in = day.replace(hour=14, minute=0, second=0, microsecond=0)
    lcd = check_in - timedelta(hours=free_until) if free_until else None
    return BookingDetails(region, timezone, check_in, lcd, lcd.isoformat() if lcd else None)


async def look_up(booking_ref: str | None, agency_id: str, item_id: str | None = None) -> BookingDetails:
    """Runs as the current principal. A booking of another agency is reported like a missing one. When the
    booking system is down the ticket is still created, without the details."""
    if booking_ref is None:
        return BookingDetails()
    get_booking: Any = getattr(travel, "get_booking", None)
    get_policy: Any = getattr(travel, "get_policy", None)
    if get_booking is None or get_policy is None:
        return stand_in(booking_ref)
    try:
        booking = await get_booking(booking_ref)
    except ProblemError as error:
        if error.code != "not_found":
            log.warning("booking_lookup_failed", booking_ref=booking_ref, code=error.code)
            return BookingDetails()
        booking = None
    if booking is None or booking.agency_id != agency_id:
        problem = FieldError(field="body.booking_ref", message="No such booking for this agency")
        raise ProblemError("validation_failed", errors=[problem])
    item = next((i for i in booking.items if i.hotel and item_id in (None, i.id)), None)
    if item is None:
        return BookingDetails()
    try:
        policy = await get_policy(booking_ref, item.id)
    except ProblemError as error:
        log.warning("policy_lookup_failed", booking_ref=booking_ref, code=error.code)
        policy = None
    return BookingDetails(
        region=item.hotel.region,
        hotel_timezone=item.hotel.timezone,
        check_in_at=item.check_in_at,
        lcd_at=policy.lcd_at if policy else None,
        lcd_local=policy.lcd_local if policy else None,
    )
