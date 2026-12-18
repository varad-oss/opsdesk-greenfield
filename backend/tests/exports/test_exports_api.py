import csv
import io
import json

import httpx
import pytest

from opsdesk.cases.testing import store
from opsdesk.core.testing import as_user


@pytest.fixture(autouse=True)
def fresh_store() -> None:
    store.cache_clear()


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
