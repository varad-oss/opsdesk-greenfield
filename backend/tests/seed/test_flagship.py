from sqlalchemy import text

from opsdesk.core import db, tenancy
from opsdesk.core.testing import DEMO_PRINCIPALS, T0, as_user
from opsdesk.seed.scenarios.flagship import flagship
from opsdesk.seed.seed import load
from opsdesk.travel import public
from opsdesk.travel.testing import FakeTravel


def test_stable_world():
    scenario = flagship(T0)
    assert scenario == flagship(T0)
    assert len(scenario.agencies) == 4 and len(scenario.users) == 14
    assert {u.id for u in scenario.users} == {p.user_id for p in DEMO_PRINCIPALS.values()}
    assert scenario.sections["travel"]["flights"][0]["reason"] == "airspace restriction"
    assert scenario.sections["travel"]["bookings"][0]["agency_notes"].endswith("Q7M4TZ")
    assert scenario.sections["cases"]["archive_rows"] == 0
    assert len(scenario.sections["knowledge"]["rules"]) == 8
    assert flagship(T0, 60000).sections["cases"]["archive_rows"] == 60000


async def test_admin_only_refresh_twice(api, owner_session, frozen_clock):
    body = {"scenario": "flagship"}
    assert (await api.post("/demo/reset", json=body)).status_code == 401
    for user in ("priya_mns", "anita", "esha", "sup_lotus"):
        assert (await api.post("/demo/reset", json=body, headers=as_user(user))).status_code == 403
    assert (await api.post("/demo/reset", json={"scenario": "other"}, headers=as_user("admin"))).status_code == 422
    for _ in range(2):
        response = await api.post("/demo/reset", json=body, headers=as_user("admin"))
        assert response.status_code == 200, response.text
        assert response.json()["summary"] == {"agencies": 4, "users": 14, "bookings": 5, "tickets": 129}
    count = await owner_session.scalar(text("select count(*) from travel.booking where agency_id='agy_mns'"))
    assert count == 3
    assert await owner_session.scalar(text("select count(*) from iam.app_user where id='usr_priya_mns'")) == 1
    assert (
        await owner_session.scalar(
            text(
                "select count(*) from cases.ticket where booking_ref='TBOH-415907' and id in ('tkt_10941','tkt_10988')"
            )
        )
        == 2
    )
    assert await owner_session.scalar(text("select count(*) from travel.refund where refund_ref='RF-77120'")) == 1


async def test_read_back_matches_fake(migrated_db, frozen_clock):
    await load(flagship(frozen_clock))
    fake = FakeTravel()
    with tenancy.use(DEMO_PRINCIPALS["priya_mns"]):
        assert await public.search_bookings() == await fake.search_bookings()
        for ref in ("TBOH-415907", "TBOH-418230", "TBOH-421664"):
            assert await public.get_booking(ref) == await fake.get_booking(ref)
            assert await public.get_payments(ref) == await fake.get_payments(ref)
        assert await public.get_refunds() == await fake.get_refunds()
    with tenancy.use(DEMO_PRINCIPALS["arjun_bnr"]):
        assert await public.search_bookings() == await fake.search_bookings() == []
    await db.dispose_engine()


async def test_rls_is_independent_of_orm(migrated_db, frozen_clock):
    await load(flagship(frozen_clock))
    for user, expected in (
        ("priya_mns", 3),
        ("arjun_bnr", 0),
        ("layla_flc", 1),
        ("wei_mrl", 1),
        ("anita", 5),
        ("sup_azure", 0),
    ):
        # A hotel reads the stays at its own property (travel_0005), never the agency's money or terms.
        hotel = {"booking": 2, "booking_item": 2} if user == "sup_azure" else {}
        with tenancy.use(DEMO_PRINCIPALS[user]):
            async with db.session() as s:
                assert await s.scalar(text("select current_user")) == "opsdesk_app"
                for table in ("booking", "booking_item", "payment", "cancellation_policy"):
                    count = await s.scalar(text(f"select count(*) from travel.{table}"))
                    assert count == hotel.get(table, expected), (user, table)
                assert not await s.scalar(
                    text(
                        "select has_table_privilege(current_user,'transactions.consent','UPDATE') "
                        "or has_table_privilege(current_user,'transactions.consent','DELETE')"
                    )
                )
    await db.dispose_engine()
