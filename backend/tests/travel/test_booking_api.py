import pytest

from opsdesk.core.testing import DEMO_PRINCIPALS, as_user, tool_context
from opsdesk.seed.scenarios.flagship import flagship
from opsdesk.seed.seed import load
from opsdesk.travel.tools import BOOKING_TOOLS, TOOLS


@pytest.fixture
async def world(migrated_db, frozen_clock):
    await load(flagship(frozen_clock))


async def test_travel_read_paths(api, world):
    requester = as_user("priya_mns")
    foreign = as_user("arjun_bnr")
    base = "/travel/bookings/TBOH-418230"
    for path in (
        base,
        base + "/policy",
        base + "/payments",
        base + "/alternatives",
        "/travel/refunds?refund_ref=RF-77120",
    ):
        assert (await api.get(path)).status_code == 401
        assert (await api.get(path, headers=as_user("sup_azure"))).status_code == 403
        refused = await api.get(path, headers=foreign)
        assert refused.status_code == 404 and refused.json()["code"] == "not_found"
        ok = await api.get(path, headers=requester)
        assert ok.status_code == 200, ok.text
    bad = await api.get(base + "/policy?item_id=bki_430115_1", headers=requester)
    assert bad.status_code == 404
    assert (await api.get("/travel/refunds", headers=foreign)).json() == []
    assert (await api.get("/travel/disruptions", headers=requester)).status_code == 403
    assert (await api.get("/travel/disruptions", headers=as_user("anita"))).status_code == 200


async def test_search_and_feed(api, world):
    async def get(path):
        result = await api.get("/travel/" + path, headers=as_user("priya_mns"))
        assert result.status_code == 200, result.text
        return result.json()

    for q in ("traveller=meera", "destination=dubai", "q=8230", "check_in_from=2026-12-20&check_in_to=2026-12-20"):
        assert [b["booking_ref"] for b in (await get("bookings?" + q))["items"]] == ["TBOH-418230"]
    page = await get("bookings?limit=1")
    assert len(page["items"]) == 1 and page["next_cursor"]
    after = await get("bookings?cursor=" + page["next_cursor"])
    assert len(after["items"]) == 2
    assert (await get("flights/SI/421/status?date=2026-12-20"))["status"] == "cancelled"
    assert (await get("advisories?airport=dxb"))[0]["id"] == "adv_dxb_airspace"
    assert await get("advisories?airport=SIN") == []
    assert (await get("refunds?refund_ref=RF-77120"))[0]["amount"]["amount_minor"] == 4275000
    assert (await get("bookings/TBOH-418230/alternatives?check_in=2026-12-21"))[0]["price_difference"][
        "amount_minor"
    ] == 0


async def test_scoped_tools(world):
    tools = {s.name: s for s in TOOLS + BOOKING_TOOLS}

    async def call(name, user, **args):
        spec = tools["travel." + name]
        ctx = tool_context(DEMO_PRINCIPALS[user].as_ai_agent())
        return await spec.handler(ctx, spec.input_model.model_validate(args))

    for name in ("get_booking", "get_cancellation_policy", "get_payments", "get_refunds", "find_alternatives"):
        result = await call(name, "arjun_bnr", booking_ref="TBOH-418230")
        assert not result.ok and result.error.code == "not_found" and not result.sources
        own = await call(name, "priya_mns", booking_ref="TBOH-418230")
        assert own.ok
    assert (await call("search_bookings", "arjun_bnr", query="Rao")).data.bookings == []
    assert len((await call("search_bookings", "priya_mns", query="Rao")).data.bookings) == 1
    denied = await call("get_refunds", "arjun_bnr", refund_ref="RF-77120")
    assert not denied.ok and denied.error.code == "not_found"
    assert (await call("get_advisories", "priya_mns", airport="DXB")).sources[0].kind == "official_advisory"
    flight = await call("get_flight_status", "priya_mns", carrier="SI", number="421", date="2026-12-20")
    assert flight.sources[0].kind == "flight_status"
