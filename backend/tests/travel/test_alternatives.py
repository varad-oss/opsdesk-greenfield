"""Availability and signed deltas for date changes and nearby properties."""

from datetime import timedelta

import pytest

from opsdesk.core import tenancy
from opsdesk.core.money import Money
from opsdesk.core.testing import DEMO_PRINCIPALS, as_user, tool_context
from opsdesk.seed.scenarios.flagship import flagship
from opsdesk.seed.seed import load
from opsdesk.travel import public
from opsdesk.travel.alternatives import offers
from opsdesk.travel.flagship import flagship_travel
from opsdesk.travel.testing import FakeTravel
from opsdesk.travel.tools import TOOLS

REF = "TBOH-418230"


def test_limits_dates_capacity_and_city(frozen_clock):
    bookings = {b.booking_ref: b for b in flagship_travel(frozen_clock).bookings}
    dubai, cancelled = bookings["TBOH-418230"], bookings["TBOH-415907"]
    singapore, today = bookings["TBOH-421664"], bookings["TBOH-430115"]

    def alternatives(booking, arrival=None, nights=None):
        return offers(booking, "alternative_hotel", arrival, nights, frozen_clock, same_rate=False)

    assert not alternatives(cancelled)
    assert not alternatives(dubai, frozen_clock.date() - timedelta(days=1))
    assert not alternatives(dubai, nights=15)
    assert not alternatives(dubai, nights=0)
    assert len(alternatives(dubai, nights=8)) == 1
    assert all("Singapore" in a.description for a in alternatives(singapore))
    assert len(alternatives(today)) == 2
    dubai.travellers *= 2
    assert [a.source.ref for a in alternatives(dubai)] == ["dxb_terrace"]
    dubai.items[0].hotel.city = "Unknown"
    assert not alternatives(dubai)


def test_same_rate_respects_exact_provider_window(frozen_clock):
    booking = flagship_travel(frozen_clock).bookings[0]
    item = booking.items[0]
    at = item.check_in_at - timedelta(minutes=2)
    assert not offers(booking, "date_change", None, None, at, same_rate=False)
    assert not offers(booking, "date_change", item.check_in, 3, at, same_rate=True)
    assert not offers(booking, "date_change", None, 2, at, same_rate=True)
    assert not offers(booking, "date_change", None, None, item.check_in_at, same_rate=True)
    (offer,) = offers(booking, "date_change", None, None, at, same_rate=True)
    assert offer.price_difference == Money.zero() and offer.valid_until == item.check_in_at
    assert (frozen_clock + timedelta(days=3)).date().isoformat() in offer.description


@pytest.mark.parametrize("name", ["priya_mns", "anita"])
async def test_offers_match_api_agent_and_fake_without_modification(api, frozen_clock, name):
    await load(flagship(frozen_clock))
    with tenancy.use(DEMO_PRINCIPALS[name]):
        before = await public.get_booking(REF)
        rows = await public.find_alternatives(REF, "alternative_hotel")
        assert rows == await FakeTravel().find_alternatives(REF, "alternative_hotel")
        assert [a.price_difference for a in rows] == [Money.rupees(-3600), Money.rupees(3600)]
        assert all(a.available and a.valid_until == frozen_clock + timedelta(minutes=30) for a in rows)
        tool = next(s for s in TOOLS if s.name == "travel.find_alternatives")
        result = await tool.handler(
            tool_context(DEMO_PRINCIPALS[name].as_ai_agent()),
            tool.input_model(booking_ref=REF, kind="alternative_hotel"),
        )
        assert result.ok and result.data.alternatives == rows and result.sources == [a.source for a in rows]
        assert await public.get_booking(REF) == before
    url = f"/travel/bookings/{REF}/alternatives"
    params = {"kind": "alternative_hotel"}
    response = await api.get(url, params=params, headers=as_user(name))
    assert response.json() == [a.model_dump(mode="json") for a in rows]
    assert (await api.get(url, params=params, headers=as_user("arjun_bnr"))).status_code == 404
    params.update(check_in="2026-12-22", nights=1)
    first = (await api.get(url, params=params, headers=as_user(name))).json()[0]
    assert "2026-12-22" in first["description"] and first["price_difference"]["amount_minor"] == -3800000
