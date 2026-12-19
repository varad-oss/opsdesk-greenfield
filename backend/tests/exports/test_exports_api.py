import csv
import io
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from opsdesk.cases.demo_tickets import load
from opsdesk.core import db, tenancy
from opsdesk.core.testing import DEMO_PRINCIPALS, as_user

pytestmark = pytest.mark.usefixtures("demo_world")


async def test_both_formats_hold_every_ticket(api: httpx.AsyncClient) -> None:
    total = len((await api.get("/tickets", params={"limit": 200}, headers=as_user("vikram"))).json()["items"])
    as_csv = await api.get("/exports/tickets.csv", headers=as_user("vikram"))
    assert as_csv.headers["content-disposition"].startswith("attachment")
    assert len(list(csv.DictReader(io.StringIO(as_csv.text)))) == total
    lines = (await api.get("/exports/tickets.ndjson", headers=as_user("vikram"))).text.splitlines()
    assert len([json.loads(line) for line in lines]) == total


async def test_exports_take_the_ticket_filters(api: httpx.AsyncClient) -> None:
    found = await api.get("/exports/tickets.ndjson", params={"booking_ref": "TBOH-415907"}, headers=as_user("vikram"))
    assert len(found.text.splitlines()) == 2


async def test_an_agent_exports_only_their_own_queue(api: httpx.AsyncClient) -> None:
    for params in ({}, {"assignee_id": "usr_omar"}):
        lines = (await api.get("/exports/tickets.ndjson", params=params, headers=as_user("anita"))).text.splitlines()
        assert {json.loads(line)["assignee_id"] for line in lines} <= {"usr_anita"}
    assert (await api.get("/exports/tickets.csv", headers=as_user("priya_mns"))).status_code == 403


async def test_spreadsheet_formulas_are_neutralised(api: httpx.AsyncClient) -> None:
    body = {"agency_id": "agy_mns", "requester_id": "usr_priya_mns", "title": '=HYPERLINK("http://x")',
            "description": "x", "created_via": "portal"}  # fmt: skip
    await api.post("/tickets", json=body, headers=as_user("priya_mns") | {"Idempotency-Key": "f"})
    rows = csv.DictReader(io.StringIO((await api.get("/exports/tickets.csv", headers=as_user("vikram"))).text))
    assert '\'=HYPERLINK("http://x")' in [row["title"] for row in rows]


@pytest.fixture
async def no_archive_afterwards(demo_world: None) -> AsyncIterator[None]:
    yield
    with tenancy.use(DEMO_PRINCIPALS["vikram"]):
        async with db.session() as session:
            await session.execute(text("DELETE FROM cases.ticket_archive"))


@pytest.mark.usefixtures("no_archive_afterwards")
async def test_archived_tickets_are_exported_and_found_by_filters(api: httpx.AsyncClient) -> None:
    async def lines(user: str, **params: str) -> list[dict[str, Any]]:
        response = await api.get("/exports/tickets.ndjson", params=params, headers=as_user(user))
        assert response.status_code == 200, response.text
        return [json.loads(line) for line in response.text.splitlines()]

    live = {row["id"] for row in await lines("vikram")}
    for _ in range(2):  # made once and then kept
        await load(archive_rows=5_000)
    rows = await lines("vikram")
    assert len(rows) == len({row["id"] for row in rows}) == len(live) + 5_000  # more than one chunk
    assert {row["id"] for row in rows[: len(live)]} == live
    archived = rows[len(live) :]
    assert [row["created_at"] for row in archived] == sorted((row["created_at"] for row in archived), reverse=True)
    assert {row["status"] for row in archived} == {"closed"}
    assert {row["sla_state"] for row in archived} == {"met", "breached"}
    assert len(await lines("vikram", status="closed", priority="p1", agency_id="agy_mns")) == 1_250
    assert {row["assignee_id"] for row in await lines("anita")} == {"usr_anita"}
    as_csv = await api.get("/exports/tickets.csv", headers=as_user("vikram"))
    assert [row["id"] for row in csv.DictReader(io.StringIO(as_csv.text))] == [row["id"] for row in rows]
    # They are out of the way everywhere else.
    page = (await api.get("/tickets", params={"status": "closed"}, headers=as_user("vikram"))).json()
    assert page["items"] == []


@pytest.mark.parametrize("format", ["csv", "ndjson"])
async def test_a_refused_filter_is_an_error_not_a_broken_file(api: httpx.AsyncClient, format: str) -> None:
    response = await api.get(f"/exports/tickets.{format}", params={"q": "\0"}, headers=as_user("vikram"))
    expected = await api.get("/tickets", params={"q": "\0"}, headers=as_user("vikram"))
    assert (response.status_code, response.json()["code"]) == (expected.status_code, expected.json()["code"])
    assert response.status_code == 422


async def test_both_formats_agree(api: httpx.AsyncClient) -> None:
    as_csv = (await api.get("/exports/tickets.csv", headers=as_user("vikram"))).text
    as_json = (await api.get("/exports/tickets.ndjson", headers=as_user("vikram"))).text
    for row, line in zip(csv.DictReader(io.StringIO(as_csv)), as_json.splitlines(), strict=True):
        record = json.loads(line)
        assert row == {name: "" if record[name] is None else str(record[name]) for name in row}
    ticket = (await api.get("/tickets/tkt_11002", headers=as_user("vikram"))).json()
    record = next(r for r in map(json.loads, as_json.splitlines()) if r["id"] == "tkt_11002")
    assert (record["sla_state"], record["created_at"]) == (ticket["sla"]["state"], ticket["created_at"])
    assert record["sla_due_at"] == ticket["sla"]["resolution_due_at"]
