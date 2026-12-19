"""At-risk and breached events, announced once (contract §10.2, §13)."""

from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text

from opsdesk.core import db, tenancy
from opsdesk.core.events import relay_once
from opsdesk.core.testing import DEMO_PRINCIPALS, as_user
from opsdesk.core.time import frozen, now
from opsdesk.sla.evaluator import evaluate_all
from opsdesk.sla.jobs import JOBS

pytestmark = pytest.mark.usefixtures("demo_world")
NEW = {
    "agency_id": "agy_bnr",
    "requester_id": "usr_arjun_bnr",
    "title": "Late check-in",
    "description": "The guest lands at night.",
    "created_via": "portal",
}


@pytest.fixture(autouse=True)
async def no_events_yet(demo_world: None) -> None:
    async with db.session() as session:
        await session.execute(text("DELETE FROM platform.outbox_event"))


@pytest.fixture
def start(demo_world: None) -> Iterator[datetime]:
    at = now()
    with frozen(at):
        yield at


async def create(api: httpx.AsyncClient, **changes: Any) -> str:
    headers = as_user("arjun_bnr") | {"Idempotency-Key": uuid4().hex}
    response = await api.post("/tickets", json=NEW | changes, headers=headers)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


async def evaluate() -> None:
    with tenancy.use(tenancy.system_principal()):  # as the job runner does
        await evaluate_all()


async def announced(ticket_id: str) -> list[tuple[str, dict[str, Any]]]:
    query = "SELECT type, data FROM platform.outbox_event WHERE type LIKE 'sla.%' AND subject = :id ORDER BY time, id"
    async with db.session() as session:
        rows = (await session.execute(text(query), {"id": ticket_id})).all()
    return [(row.type, row.data) for row in rows]


async def test_the_seeded_tickets_show_at_risk(api: httpx.AsyncClient) -> None:
    items = (await api.get("/views/at_risk", headers=as_user("anita"))).json()["items"]
    states = {item["ticket_number"]: item["sla"]["state"] for item in items}
    assert {states[number] for number in ("OD-11002", "OD-11007", "OD-11011")} == {"at_risk"}
    assert [i["sla"]["resolution_due_at"] for i in items] == sorted(i["sla"]["resolution_due_at"] for i in items)
    await evaluate()
    for number in (11002, 11007, 11011):
        assert [type_ for type_, _ in await announced(f"tkt_{number}")] == ["sla.ticket.at_risk"]


async def test_each_state_is_announced_once_and_on_time(api: httpx.AsyncClient, start: datetime) -> None:
    ticket = await create(api)  # p3: 24 hours, at risk for the last 6
    for hours, types in ((17.9, []), (18, ["at_risk"]), (20, ["at_risk"]), (24, ["at_risk", "breached"])):
        with frozen(start + timedelta(hours=hours)):
            await evaluate()
            await evaluate()
        assert [type_.split(".")[-1] for type_, _ in await announced(ticket)] == types, hours
    (_, risk), (_, breach) = await announced(ticket)
    due_at = (start + timedelta(hours=24)).isoformat()
    assert {key: risk[key] for key in ("minutes_remaining", "due_reason")} == {
        "minutes_remaining": 360,
        "due_reason": "priority",
    }
    for data in (risk, breach):
        assert (data["ticket_id"], datetime.fromisoformat(data["due_at"]).isoformat()) == (ticket, due_at)


async def test_a_new_due_time_is_announced_again(api: httpx.AsyncClient, start: datetime) -> None:
    ticket = await create(api)
    with frozen(start + timedelta(hours=19)):
        await evaluate()
        await api.patch(f"/tickets/{ticket}", json={"priority": "p4"}, headers=as_user("anita"))
        await evaluate()
        assert len(await announced(ticket)) == 1
    with frozen(start + timedelta(hours=60)):
        await evaluate()
    assert [type_ for type_, _ in await announced(ticket)] == ["sla.ticket.at_risk"] * 2


async def test_paused_and_finished_tickets_stay_quiet(api: httpx.AsyncClient, start: datetime) -> None:
    for status in ("pending", "resolved"):
        ticket = await create(api, title=status)
        path = f"/tickets/{ticket}/status"
        await api.post(path, json={"to": "open"}, headers=as_user("anita"))
        assert (await api.post(path, json={"to": status}, headers=as_user("anita"))).status_code == 200
        with frozen(start + timedelta(hours=30)):
            await evaluate()
        assert await announced(ticket) == []


async def test_a_change_of_the_ticket_is_evaluated_at_once(api: httpx.AsyncClient, start: datetime) -> None:
    ticket = await create(api)
    with frozen(start + timedelta(hours=3)):
        await api.patch(f"/tickets/{ticket}", json={"priority": "p1"}, headers=as_user("anita"))
        while await relay_once():
            pass
    assert [type_ for type_, _ in await announced(ticket)] == ["sla.ticket.breached"]


async def test_the_clock_of_another_agency_stays_hidden(api: httpx.AsyncClient) -> None:
    await evaluate()
    with tenancy.use(DEMO_PRINCIPALS["arjun_bnr"]):
        async with db.session() as session:
            agencies = set(await session.scalars(text("SELECT agency_id FROM sla.sla_clock")))
    assert agencies == {"agy_bnr"}


def test_the_evaluator_runs_every_minute() -> None:
    assert [(spec.kind, spec.every_s) for spec in JOBS] == [("sla.evaluate", 60)]
