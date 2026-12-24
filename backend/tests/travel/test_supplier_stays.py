"""A hotel sees the stays booked at its property, from every agency, and nothing else: no other hotel's stays and
none of the agency's money."""

import pytest
from sqlalchemy import text

from opsdesk.core import db, tenancy
from opsdesk.core.testing import DEMO_PRINCIPALS, as_user
from opsdesk.seed.scenarios.flagship import flagship
from opsdesk.seed.seed import load


@pytest.fixture
async def world(migrated_db, frozen_clock):
    await load(flagship(frozen_clock))


async def test_a_hotel_sees_its_own_stays_from_every_agency(api, world):
    response = await api.get("/supplier-portal/stays", headers=as_user("sup_azure"))
    assert response.status_code == 200, response.text
    stays = response.json()
    assert {s["booking_ref"] for s in stays} == {"TBOH-418230", "TBOH-430115"}
    rao = next(s for s in stays if s["booking_ref"] == "TBOH-418230")
    assert rao["guests"] == ["Anil Rao", "Meera Rao"]
    assert rao["hotel"] == "Azure Creek Hotel"
    assert rao["nights"] == 3 and rao["check_in"] < rao["check_out"]
    assert [s["check_in"] for s in stays] == sorted(s["check_in"] for s in stays)


async def test_a_stay_carries_no_agency_money_or_notes(api, world):
    stays = (await api.get("/supplier-portal/stays", headers=as_user("sup_azure"))).json()
    for stay in stays:
        assert not {"total", "paid", "price", "agency_id", "agency_notes", "payments"} & set(stay)
        assert "amount_minor" not in str(stay)


async def test_another_hotel_sees_only_its_own(api, world):
    stays = (await api.get("/supplier-portal/stays", headers=as_user("sup_lotus"))).json()
    assert {s["booking_ref"] for s in stays} == {"TBOH-415907"}


async def test_only_hotels_use_the_stays_list(api, world):
    assert (await api.get("/supplier-portal/stays")).status_code == 401
    for user in ("priya_mns", "anita"):
        assert (await api.get("/supplier-portal/stays", headers=as_user(user))).status_code == 403, user


async def test_the_database_shows_a_hotel_only_its_own_bookings(world):
    """Row-level security: a hotel reads stays via the projection and never booking financials."""
    with tenancy.use(DEMO_PRINCIPALS["sup_azure"]):
        async with db.session() as session:
            stays_refs = set((await session.execute(text("SELECT booking_ref FROM travel.supplier_stays()"))).scalars())
            raw_bookings = (await session.execute(text("SELECT count(*) FROM travel.booking"))).scalar_one()
            items = set((await session.execute(text("SELECT supplier_id FROM travel.booking_item"))).scalars())
            guests = set((await session.execute(text("SELECT full_name FROM travel.traveller"))).scalars())
            payments = (await session.execute(text("SELECT count(*) FROM travel.payment"))).scalar_one()
    assert stays_refs == {"TBOH-418230", "TBOH-430115"}
    assert raw_bookings == 0
    assert items == {"sup_azure_creek"}
    assert guests == {"Anil Rao", "Meera Rao", "Zara Noor"}
    assert payments == 0
