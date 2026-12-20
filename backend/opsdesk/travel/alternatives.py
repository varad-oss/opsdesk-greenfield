"""Read-only synthetic room offers. All rates are in whole INR per night."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from opsdesk.core.money import Money
from opsdesk.core.types import SourceRef
from opsdesk.travel.schemas import Alternative, Booking


@dataclass(frozen=True)
class Room:
    code: str
    name: str
    nightly_inr: int
    capacity: int
    max_nights: int


INVENTORY = {
    ("Dubai", "Asia/Dubai"): (
        Room("dxb_quay", "Palm Quay Hotel", 17200, 2, 7),
        Room("dxb_terrace", "Dhow Terrace Suites", 19600, 4, 14),
    ),
    ("Singapore", "Asia/Singapore"): (
        Room("sin_arcade", "Orchid Arcade Hotel", 13800, 2, 7),
        Room("sin_lantern", "Lantern Wharf Suites", 15700, 3, 10),
    ),
    ("Phuket", "Asia/Bangkok"): (
        Room("hkt_sands", "Amber Sands Resort", 13200, 2, 5),
        Room("hkt_pines", "Bay Pines Villas", 15900, 4, 10),
    ),
}


def offers(
    booking: Booking, kind: str, check_in: date | None, nights: int | None, at: datetime, *, same_rate: bool
) -> list[Alternative]:
    if booking.status != "confirmed" or len(booking.items) != 1:
        return []
    item = booking.items[0]
    hotel = item.hotel
    if not hotel or item.status != "confirmed" or not item.check_in or not item.check_in_at:
        return []
    today = at.astimezone(ZoneInfo(hotel.timezone)).date()
    expires = at + timedelta(minutes=30)
    if kind == "date_change":
        if not same_rate or item.supplier_id != "sup_azure_creek" or item.check_in_at <= at:
            return []
        arrival = item.check_in + timedelta(days=1)
        if check_in not in (None, arrival) or nights not in (None, hotel.nights) or arrival <= today:
            return []
        return [
            Alternative(
                kind="date_change",
                booking_ref=booking.booking_ref,
                description=f"Move the stay to {arrival}",
                price_difference=Money.zero(),
                available=True,
                valid_until=min(expires, item.check_in_at),
                source=SourceRef(kind="booking_system", ref=item.id, label="Demo same-rate inventory", as_of=at),
            )
        ]
    if kind != "alternative_hotel":
        return []
    arrival = check_in or item.check_in
    duration = nights if nights is not None else hotel.nights
    if arrival < today or duration <= 0 or (item.check_out and item.check_out <= today):
        return []
    results = []
    for room in INVENTORY.get((hotel.city, hotel.timezone), ()):
        if room.name == hotel.name or room.capacity < len(booking.travellers) or duration > room.max_nights:
            continue
        total = Money.rupees(room.nightly_inr * duration)
        unit = "night" if duration == 1 else "nights"
        results.append(
            Alternative(
                kind="alternative_hotel",
                booking_ref=booking.booking_ref,
                description=f"{room.name}, {hotel.city} · {arrival} · {duration} {unit} · Breakfast included",
                price_difference=total - item.price,
                available=True,
                valid_until=expires,
                source=SourceRef(kind="booking_system", ref=room.code, label="Demo hotel inventory", as_of=at),
            )
        )
    return sorted(results, key=lambda r: r.price_difference.amount_minor)
