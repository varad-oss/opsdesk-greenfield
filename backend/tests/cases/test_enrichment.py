"""Hotel and deadline details copied from the booking (prompt §8.3)."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as Obj
from typing import Any

import pytest

from opsdesk.cases import public
from opsdesk.cases.public import CreateTicket, Ticket
from opsdesk.cases.rules import default_priority
from opsdesk.core import tenancy
from opsdesk.core.errors import ProblemError, not_found
from opsdesk.core.testing import DEMO_PRINCIPALS
from opsdesk.core.time import now
from opsdesk.travel import public as travel

pytestmark = pytest.mark.usefixtures("demo_world")
CHECK_IN = datetime(2027, 1, 10, 10, 0, tzinfo=UTC)
LCD = CHECK_IN - timedelta(hours=72)


async def create(booking_ref: str, agency: str = "mns", user: str = "priya_mns") -> Ticket:
    with tenancy.use(DEMO_PRINCIPALS[user]):
        return await public.create_ticket(
            CreateTicket(
                agency_id=f"agy_{agency}",
                requester_id=f"usr_{user}",
                title="Cancel the hotel",
                description="Please cancel.",
                booking_ref=booking_ref,
                created_via="portal",
            )
        )


async def test_the_flagship_booking_fills_the_cancellation_deadline() -> None:
    ticket = await create("TBOH-418230")
    assert (ticket.region, ticket.hotel_timezone) == ("middle_east", "Asia/Dubai")
    assert ticket.check_in_at is not None
    assert ticket.lcd_at == ticket.check_in_at - timedelta(hours=72)
    assert ticket.lcd_local is not None
    assert ticket.lcd_local.endswith("T14:00:00+04:00")


def booking(agency_id: str = "agy_mns", item_id: str = "bki_hotel01") -> Any:
    hotel = Obj(region="southeast_asia", timezone="Asia/Singapore")
    flight = Obj(id="bki_flight01", hotel=None, check_in_at=None)
    return Obj(agency_id=agency_id, items=[flight, Obj(id=item_id, hotel=hotel, check_in_at=CHECK_IN)])


@pytest.fixture
def real_travel(monkeypatch: pytest.MonkeyPatch) -> Any:
    """travel.public as the contract describes it, before M3 has delivered it."""

    async def get_booking(ref: str) -> Any:
        if ref == "TBOH-500001":
            return booking()
        if ref == "TBOH-500002":
            return booking("agy_bnr")
        if ref == "TBOH-500003":
            raise ProblemError("upstream_unavailable")
        raise not_found("booking")

    async def get_policy(ref: str, item_id: str | None = None) -> Any:
        assert item_id == "bki_hotel01"
        return Obj(lcd_at=LCD, lcd_local="2027-01-07T18:00:00+08:00")

    monkeypatch.setattr(travel, "get_booking", get_booking, raising=False)
    monkeypatch.setattr(travel, "get_policy", get_policy, raising=False)


async def test_details_come_from_travel_once_it_exists(real_travel: None) -> None:
    ticket = await create("TBOH-500001")
    assert (ticket.region, ticket.hotel_timezone) == ("southeast_asia", "Asia/Singapore")
    assert (ticket.check_in_at, ticket.lcd_at) == (CHECK_IN, LCD)
    assert ticket.lcd_local == "2027-01-07T18:00:00+08:00"


@pytest.mark.parametrize("ref", ["TBOH-500002", "TBOH-599999"])
async def test_a_foreign_booking_looks_like_a_missing_one(real_travel: None, ref: str) -> None:
    for user in ("priya_mns", "anita"):
        with tenancy.use(DEMO_PRINCIPALS[user]), pytest.raises(ProblemError) as caught:
            await public.create_ticket(
                CreateTicket(
                    agency_id="agy_mns",
                    requester_id="usr_priya_mns",
                    title="x",
                    description="x",
                    booking_ref=ref,
                    created_via="ops",
                )
            )
        assert caught.value.code == "validation_failed"
        assert caught.value.errors is not None
        assert caught.value.errors[0].message == "No such booking for this agency"


async def test_a_ticket_is_still_created_when_the_booking_system_is_down(real_travel: None) -> None:
    ticket = await create("TBOH-500003")
    assert (ticket.booking_ref, ticket.lcd_at, ticket.region) == ("TBOH-500003", None, None)


@pytest.mark.parametrize(
    ("hours", "intent", "expected"),
    [
        (5, None, "p1"),
        (-5, "overbooking_relocation", "p1"),
        (23.9, "cancellation", "p1"),
        (24.1, "cancellation", "p3"),
        (-12.1, None, "p3"),
        (5, "invoice_request", "p3"),
        (None, "cancellation", "p3"),
    ],
)
def test_a_stay_that_starts_within_a_day_is_urgent(hours: float | None, intent: str | None, expected: str) -> None:
    check_in = now() + timedelta(hours=hours) if hours is not None else None
    assert default_priority(check_in, intent) == expected
