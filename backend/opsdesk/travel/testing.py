"""Fakes for consumers of travel. Placeholder: M3 replaces it with typed DTOs in M3-02."""

from datetime import timedelta
from typing import Any

from opsdesk.core.errors import not_found
from opsdesk.core.time import iso_z, now


class FakeTravel:
    """Contract-shaped excerpts of the flagship bookings (contract §16.2), as plain JSON values."""

    def __init__(self) -> None:
        self.bookings: dict[str, dict[str, Any]] = {
            "TBOH-418230": self._hotel(
                "TBOH-418230", "Anil Rao", "Azure Creek Hotel", "Dubai", "middle_east", "Asia/Dubai", 2
            ),
            "TBOH-415907": self._hotel(
                "TBOH-415907", "Kapoor", "Lotus Bay Resort", "Phuket", "southeast_asia", "Asia/Bangkok", -5
            )
            | {"status": "cancelled"},
            "TBOH-421664": self._hotel(
                "TBOH-421664",
                "Lakshmi Iyer",
                "Harbourlight Hotel",
                "Singapore",
                "southeast_asia",
                "Asia/Singapore",
                30,
            ),
        }

    @staticmethod
    def _hotel(ref: str, lead: str, name: str, city: str, region: str, tz: str, days: int) -> dict[str, Any]:
        check_in = now() + timedelta(days=days)
        return {
            "booking_ref": ref,
            "agency_id": "agy_mns",
            "status": "confirmed",
            "lead_traveller": lead,
            "items": [
                {
                    "type": "hotel",
                    "hotel": {"name": name, "city": city, "region": region, "timezone": tz},
                    "check_in_at": iso_z(check_in),
                }
            ],
        }

    async def get_booking(self, booking_ref: str) -> dict[str, Any]:
        if booking_ref not in self.bookings:
            raise not_found("booking")
        return self.bookings[booking_ref]
