from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given
from hypothesis import strategies as st

from opsdesk.core.errors import ProblemError
from opsdesk.core.money import Money
from opsdesk.core.testing import T0
from opsdesk.travel.flagship import flagship_travel
from opsdesk.travel.policy import charge, evaluate

world = flagship_travel(T0)
booking = world.bookings[0]
item = booking.items[0]
terms = world.policies[0]


@pytest.mark.parametrize(
    ("minutes", "rupees"),
    [(4321, 0), (4320, 18400), (4319, 18400), (1441, 18400), (1440, 55200), (1439, 55200), (0, 55200), (-1, 55200)],
)
def test_exact_cutoff(minutes: int, rupees: int) -> None:
    assert item.check_in_at
    policy = evaluate(terms, item, item.check_in_at - timedelta(minutes=minutes))
    assert charge(policy, item, booking.paid) == Money.rupees(rupees)


def test_hotel_days_and_deadline():
    p = evaluate(terms, item, T0)
    assert p.lcd_local == "2026-12-17T14:00:00+04:00"
    assert p.lcd_at == datetime(2026, 12, 17, 10, tzinfo=UTC)
    assert p.tiers[p.current_tier_index].label == "1 night"


def test_midnight_after_spring_dst_change():
    arrival = datetime(2026, 3, 10, 0, tzinfo=ZoneInfo("America/New_York"))
    local = terms.model_copy(update={"timezone": "America/New_York"})
    hotel = item.model_copy(update={"check_in_at": arrival})
    p = evaluate(local, hotel, datetime(2026, 3, 7, 4, tzinfo=UTC))
    assert p.lcd_local == "2026-03-06T23:00:00-05:00"
    assert p.current_tier_index == 1


def test_non_refundable_rate_has_no_free_period():
    nonref = item.model_copy(update={"refundable": False})
    p = evaluate(terms, nonref, booking.created_at, booked_at=booking.created_at)
    assert p.lcd_at == booking.created_at and charge(p, nonref, booking.paid) == booking.paid


def test_malformed_intervals_are_not_priced():
    invalid = terms.model_copy(deep=True)
    invalid.tiers[0].to_hours_before_check_in = 54
    with pytest.raises(ProblemError, match="policy_violation"):
        evaluate(invalid, item, T0)


@given(st.sampled_from(["percent", "fixed", "nights", "none"]), st.integers(0, 10**7), st.integers(0, 10**8))
def test_charge_never_exceeds_price_or_paid(kind, value, paid):
    p = evaluate(terms, item, T0)
    p.tiers[1].charge_type = kind
    p.tiers[1].value = value
    result = charge(p, item, Money(amount_minor=paid))
    assert 0 <= result.amount_minor <= min(item.price.amount_minor, paid)


def test_fixed_is_in_minor_units():
    p = evaluate(terms, item, T0)
    p.tiers[1].charge_type = "fixed"
    p.tiers[1].value = 1337
    assert charge(p, item, booking.paid).amount_minor == 1337
