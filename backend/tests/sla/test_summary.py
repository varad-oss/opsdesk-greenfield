"""Counts of unfinished tickets by SLA state, for leads (M2-18)."""

from collections import Counter
from datetime import timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest

from opsdesk.core.testing import as_user
from opsdesk.core.time import frozen, now

pytestmark = pytest.mark.usefixtures("demo_world")


async def summary(api: httpx.AsyncClient) -> dict[str, int]:
    response = await api.get("/sla/summary", headers=as_user("vikram"))
    assert response.status_code == 200, response.text
    return dict(response.json())


async def every_ticket(api: httpx.AsyncClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    cursor = None
    while True:
        query = {"limit": 200} | ({"cursor": cursor} if cursor else {})
        page = (await api.get("/tickets", params=query, headers=as_user("vikram"))).json()
        found += page["items"]
        cursor = page["next_cursor"]
        if cursor is None:
            return found


async def test_the_counts_match_the_tickets_of_every_agency(api: httpx.AsyncClient) -> None:
    with frozen(now()):
        counts = await summary(api)
        unfinished = [t for t in await every_ticket(api) if t["status"] not in ("resolved", "closed")]
    states = Counter(t["sla"]["state"] for t in unfinished)
    assert len({t["agency_id"] for t in unfinished}) > 1
    assert {state: counts[state] for state in ("breached", "at_risk", "ok", "paused")} == {
        state: states[state] for state in ("breached", "at_risk", "ok", "paused")
    }
    assert counts["open"] == len(unfinished)
    assert counts["unassigned"] == sum(t["assignee_id"] is None and t["status"] != "escalated" for t in unfinished)


async def test_a_ticket_moves_between_the_counts_and_leaves_when_it_is_resolved(api: httpx.AsyncClient) -> None:
    start = now()
    with frozen(start):
        before = await summary(api)
        new = {"agency_id": "agy_bnr", "requester_id": "usr_arjun_bnr", "title": "Late check-in",
               "description": "The guest lands at night.", "created_via": "portal"}  # fmt: skip
        created = await api.post("/tickets", json=new, headers=as_user("arjun_bnr") | {"Idempotency-Key": uuid4().hex})
        assert created.status_code == 201, created.text
        after = await summary(api)
    assert (after["open"], after["ok"]) == (before["open"] + 1, before["ok"] + 1)

    path = f"/tickets/{created.json()['id']}/status"
    with frozen(start + timedelta(hours=25)):  # p3 is due after 24 hours
        late = await summary(api)
        for to in ("open", "resolved"):
            assert (await api.post(path, json={"to": to}, headers=as_user("anita"))).status_code == 200
        done = await summary(api)
    assert (done["open"], done["breached"]) == (late["open"] - 1, late["breached"] - 1)


@pytest.mark.parametrize(("name", "status"), [("esha", 200), ("anita", 403), ("priya_mns", 403)])
async def test_only_leads_read_the_counts(api: httpx.AsyncClient, name: str, status: int) -> None:
    assert (await api.get("/sla/summary", headers=as_user(name))).status_code == status
