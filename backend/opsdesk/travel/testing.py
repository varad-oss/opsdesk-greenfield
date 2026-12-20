"""In-memory facade for consumers without a database."""

from datetime import date

from opsdesk.core.errors import not_found
from opsdesk.core.time import now
from opsdesk.travel.alternatives import offers
from opsdesk.travel.flagship import flagship_travel
from opsdesk.travel.public import matches, snapshot, visible
from opsdesk.travel.schemas import Alternative, Booking, BookingSnapshot, CancellationPolicy, Payment, Refund


class FakeTravel:
    def __init__(self) -> None:
        self.data = flagship_travel(now())
        self.bookings = {b.booking_ref: b for b in self.data.bookings}

    def _visible(self, booking: Booking) -> bool:
        return visible(booking)

    async def get_booking(self, booking_ref: str) -> BookingSnapshot:
        b = self.bookings.get(booking_ref)
        if b is None or not self._visible(b):
            raise not_found("booking")
        terms = next((p for p in self.data.policies if p.booking_item_id == b.items[0].id), None)
        return snapshot(b, terms)

    async def get_policy(self, booking_ref: str, item_id: str | None = None) -> CancellationPolicy:
        p = (await self.get_booking(booking_ref)).policy
        if not p or item_id not in (None, p.booking_item_id):
            raise not_found("policy")
        return p

    async def search_bookings(
        self,
        q: str | None = None,
        traveller: str | None = None,
        check_in_from: date | None = None,
        check_in_to: date | None = None,
        destination: str | None = None,
    ) -> list[Booking]:
        return sorted(
            (
                b
                for b in self.bookings.values()
                if self._visible(b) and matches(b, q, traveller, check_in_from, check_in_to, destination)
            ),
            key=lambda b: b.booking_ref,
        )

    async def get_payments(self, booking_ref: str) -> list[Payment]:
        await self.get_booking(booking_ref)
        return [p for p in self.data.payments if p.booking_ref == booking_ref]

    async def get_refunds(self, booking_ref: str | None = None, refund_ref: str | None = None) -> list[Refund]:
        if booking_ref is not None:
            await self.get_booking(booking_ref)
        rows = [
            r
            for r in self.data.refunds
            if self._visible(self.bookings[r.booking_ref])
            and booking_ref in (None, r.booking_ref)
            and refund_ref in (None, r.refund_ref)
        ]
        if not rows and refund_ref is not None:
            raise not_found("refund")
        return rows

    async def find_alternatives(
        self, booking_ref: str, kind: str = "date_change", check_in: date | None = None, nights: int | None = None
    ) -> list[Alternative]:
        return offers(await self.get_booking(booking_ref), kind, check_in, nights, now(), same_rate=True)
