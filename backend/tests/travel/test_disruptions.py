"""Detection, incident lifecycle, event replay and cross-agency staff access."""

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import text

from opsdesk.core import db, tenancy, time
from opsdesk.core.errors import ProblemError
from opsdesk.core.testing import DEMO_PRINCIPALS, as_user
from opsdesk.seed.scenarios.flagship import flagship
from opsdesk.seed.seed import load
from opsdesk.travel.disruptions import Leg, signals
from opsdesk.travel.flagship import flagship_travel
from opsdesk.travel.jobs import detect_disruptions
from opsdesk.travel.models import FlightStatusRow


def test_cancellations_use_distinct_services_at_the_same_airport(frozen_clock):
    flight = flagship_travel(frozen_clock).flights[0]
    duplicate = flight.model_copy(update={"airports": ["DXB", "dxb", " DXB "]})
    older = frozen_clock - timedelta(hours=6)
    second = flight.model_copy(update={"number": "422", "airports": ["DXB", "SIN"]})
    third = flight.model_copy(update={"number": "423", "airports": ["DXB"], "updated_at": older})
    assert not signals([], [flight, duplicate, second, third], frozen_clock)
    third.updated_at += timedelta(seconds=1)
    result = signals([], [flight, duplicate, second, third], frozen_clock)
    assert len(result) == 1 and result[0].airports == ["DXB"]
    alert = result[0]
    assert alert.kind == "flight_cancellations" and alert.end == frozen_clock + timedelta(seconds=1)
    assert Leg("a", {"DXB"}, frozen_clock, service=("SI", "421", flight.date)).affected(alert)
    assert not Leg("b", {"DXB"}, frozen_clock, service=("SI", "777", flight.date)).affected(alert)
    assert not Leg("c", {"SIN"}, frozen_clock, check_in=flight.date).affected(alert)
    assert Leg("d", {"DXB"}, frozen_clock, check_in=flight.date).affected(alert)
    assert not Leg("e", {"DXB"}, frozen_clock, check_in=flight.date + timedelta(days=1)).affected(alert)
    for change in [{"status": "scheduled"}, {"updated_at": frozen_clock + timedelta(hours=1)}, {"airports": ["SIN"]}]:
        assert not signals([], [flight, second, third.model_copy(update=change)], frozen_clock)


def test_critical_advisory_matches_only_inside_its_window(frozen_clock):
    data = flagship_travel(frozen_clock)
    a = data.advisories[0]
    assert not signals([a], [], a.valid_to)
    assert not signals([a], [], a.valid_from - timedelta(seconds=1))
    assert not signals([a.model_copy(update={"severity": "warning"})], [], frozen_clock)
    assert not signals([a.model_copy(update={"airports": []})], [], frozen_clock)
    signal = signals([a], [], a.valid_from)[0]
    assert Leg("a", {"DWC"}, a.valid_from).affected(signal)
    assert not Leg("b", {"DXB"}, a.valid_to).affected(signal)
    assert not Leg("c", {"HKT"}, frozen_clock).affected(signal)


async def scan():
    with tenancy.use(tenancy.system_principal()):
        await detect_disruptions({})


async def current(api):
    result = await api.get("/travel/disruptions", headers=as_user("anita"))
    assert result.status_code == 200, result.text
    return result.json()


async def test_flagship_alert_impact_replay_and_access(api, owner_session, frozen_clock):
    # Other suites may clear outbox history while leaving the seeded alert active.
    # Downgrade the advisory first so this test witnesses a new incident opening.
    warning = flagship(frozen_clock)
    warning.sections["travel"]["advisories"][0]["severity"] = "warning"
    await load(warning)
    assert not any(a["kind"] == "airspace_closure" for a in await current(api))
    data = flagship(frozen_clock)
    await load(data)
    flight = data.sections["travel"]["flights"][0]
    status = await api.get(
        "/travel/flights/SI/421/status", params={"date": flight["date"]}, headers=as_user("priya_mns")
    )
    assert status.json()["reason"] == "airspace restriction"
    assert status.json()["rebooking_options"] == [f"SI 421 on {(frozen_clock + timedelta(days=3)).date()}"]
    alert = next(a for a in await current(api) if a["kind"] == "airspace_closure")
    assert alert["affected_booking_refs"] == ["TBOH-418230", "TBOH-430115"]
    assert alert["airports"] == ["DWC", "DXB"]
    assert alert["source_refs"][0]["ref"] == "adv_dxb_airspace"
    for name in ("priya_mns", "sup_azure"):
        response = await api.get("/travel/disruptions", headers=as_user(name))
        assert response.status_code == 403 and "TBOH-" not in response.text
        with tenancy.use(DEMO_PRINCIPALS[name]):
            async with db.session() as s:
                assert await s.scalar(text("SELECT count(*) FROM travel.disruption")) == 0
                assert await s.scalar(text("SELECT count(*) FROM travel.booked_agencies()")) == 0
    with tenancy.use(tenancy.system_principal("agy_mns")), pytest.raises(ProblemError, match="forbidden"):
        await detect_disruptions({})
    await load(data)
    await asyncio.gather(scan(), scan())
    assert alert in await current(api)
    outbox = await owner_session.scalars(
        text("SELECT data FROM platform.outbox_event WHERE subject=:id AND type='travel.disruption.detected'"),
        {"id": alert["id"]},
    )
    event = outbox.one()
    assert event["affected_count"] == 2 and "affected_booking_refs" not in event
    with time.frozen(frozen_clock + timedelta(days=4)):
        assert alert not in await current(api)


async def test_job_groups_flight_reports_and_retires_a_correction(api, owner_session, frozen_clock):
    await load(flagship(frozen_clock))
    base = flagship_travel(frozen_clock).flights[0]
    rows = []
    for n in ["902", "903"]:
        record = base.model_copy(
            update={"number": n, "airports": ["DXB", "SIN"], "source": base.source.model_copy(update={"ref": "SI" + n})}
        )
        row = FlightStatusRow(
            id="SI" + n, carrier="SI", number=n, date=base.date, details=record.model_dump(mode="json")
        )
        owner_session.add(row)
        rows.append(row)
    await owner_session.commit()
    try:
        await asyncio.gather(scan(), scan())
        alerts = [a for a in await current(api) if a["kind"] == "flight_cancellations"]
        assert len(alerts) == 1
        assert alerts[0]["affected_booking_refs"] == ["TBOH-418230"]
        assert len(alerts[0]["source_refs"]) == 3
        rows[0].details = rows[0].details | {"status": "scheduled"}
        await owner_session.commit()
        await scan()
        assert all(a["kind"] != "flight_cancellations" for a in await current(api))
    finally:
        for row in rows:
            await owner_session.delete(row)
        await owner_session.commit()
        await scan()
