"""Agency isolation over everything Machine 2 serves: no one outside Falcon Crest learns anything about its ticket.

A new endpoint must be added to ROUTES, and a new table must be protected or listed as shared, or this fails.
"""

import asyncio
from collections.abc import AsyncIterator
from typing import Any, NamedTuple

import httpx
import pytest
from sqlalchemy import text

from opsdesk.cases import duplicates
from opsdesk.cases.demo_tickets import load as load_demo_tickets
from opsdesk.core import db, events, tenancy
from opsdesk.core.events import EventEnvelope
from opsdesk.core.ids import new_id
from opsdesk.core.testing import DEMO_PRINCIPALS, as_user
from opsdesk.insights import jobs as insights_jobs
from opsdesk.platform import stream
from opsdesk.platform.public import notify
from opsdesk.sla import jobs as sla_jobs

OWNER, STAFF = "layla_flc", "vikram"
OUTSIDERS = ("arjun_bnr", "sup_azure")  # another agency, and a supplier
SECRET = "Zanzibar honeymoon"  # only Falcon Crest's ticket and its messages say this
SCHEMAS = ("iam", "cases", "routing", "sla", "insights", "platform")


class Victim(NamedTuple):
    ticket: str
    escalation: str
    theme: str
    notification: str


class Route(NamedTuple):
    agency: int  # the status another agency gets
    supplier: int
    body: dict[str, Any] | None = None
    shown_to_staff: bool = False  # staff do see the ticket here, so a leak would be noticed


NEW = {"agency_id": "agy_flc", "requester_id": "usr_layla_flc", "title": "Mine now", "description": "x",
       "created_via": "portal"}  # fmt: skip
ROUTES = {
    "POST /auth/login": Route(401, 401, {"email": "layla@falconcrest.example", "password": "a guess"}),
    "GET /auth/me": Route(200, 200),
    "GET /agencies": Route(403, 403),
    "GET /users": Route(403, 403),
    "GET /presence/me": Route(403, 403),
    "PUT /presence/me": Route(403, 403, {"status": "online"}),
    "GET /presence": Route(403, 403),
    "GET /tickets": Route(200, 200, shown_to_staff=True),
    "POST /tickets": Route(404, 403, NEW),
    "GET /tickets/{ticket}": Route(404, 404, shown_to_staff=True),
    "PATCH /tickets/{ticket}": Route(404, 404, {"title": "Changed"}),
    "POST /tickets/{ticket}/status": Route(403, 403, {"to": "resolved"}),
    "POST /tickets/{ticket}/messages": Route(404, 404, {"kind": "public", "body": "Hello"}),
    "GET /tickets/{ticket}/messages": Route(404, 404, shown_to_staff=True),
    "GET /tickets/{ticket}/timeline": Route(404, 404, shown_to_staff=True),
    "GET /tickets/{ticket}/linked": Route(404, 404),
    "GET /tickets/{ticket}/rating": Route(404, 404),
    "PUT /tickets/{ticket}/rating": Route(404, 403, {"score": 1}),
    "POST /tickets/{ticket}/assign": Route(403, 403, {"assignee_id": "usr_anita"}),
    "POST /tickets/{ticket}/unassign": Route(403, 403),
    "POST /tickets/{ticket}/route": Route(403, 403),
    "GET /tickets/{ticket}/routing": Route(403, 403, shown_to_staff=True),
    "POST /tickets/{ticket}/escalate": Route(403, 403, {"reason": "Help"}),
    "GET /escalations": Route(403, 403, shown_to_staff=True),
    "POST /escalations/{escalation}/accept": Route(403, 403),
    "POST /escalations/{escalation}/resolve": Route(403, 403, {}),
    "POST /escalations/{escalation}/return": Route(403, 403, {}),
    "GET /views": Route(403, 403),
    "GET /views/triage": Route(403, 403),
    "GET /intents": Route(200, 200),
    "POST /intents/suggest": Route(200, 200, {"text": SECRET[:8]}),
    "GET /sla/policies": Route(403, 403),
    "GET /sla/summary": Route(403, 403),
    "GET /insights/themes": Route(403, 403),
    "GET /insights/themes/{theme}/tickets": Route(403, 403, shown_to_staff=True),
    "POST /insights/themes/{theme}/product-link": Route(403, 403, {"system": "jira", "key_or_url": "OPS-1"}),
    "POST /insights/recompute": Route(403, 403),
    "GET /exports/tickets.csv": Route(403, 403, shown_to_staff=True),
    "GET /exports/tickets.ndjson": Route(403, 403, shown_to_staff=True),
    "GET /audit": Route(403, 403),
    "GET /notifications": Route(200, 200),
    "POST /notifications/{notification}/read": Route(404, 404),
    "GET /health": Route(200, 200),
}
SEPARATE = {"GET /events/stream"}  # it never ends; tested on its own below
# Tables without an agency's rows behind row-level security, and why that is right.
SHARED = {
    "insights.theme": "labels, for staff endpoints",
    "platform.outbox_event": "the relay delivers every agency's events; stream.visible() filters them",
    "platform.job": "internal work queue",
    "platform.notification": "belongs to a person, and is read by person",
    "platform.idempotency_record": "answers for retried requests, kept and read by person",
}


@pytest.fixture
async def victim(api: httpx.AsyncClient, demo_world: None) -> AsyncIterator[Victim]:
    async def post(user: str, path: str, body: dict[str, Any]) -> Any:
        response = await api.post(path, json=body, headers=as_user(user) | {"Idempotency-Key": new_id("msg")})
        assert response.is_success, response.text
        return response.json()

    asked = {"title": f"Refund delay, {SECRET}", "description": f"{SECRET}: the refund is late.",
             "intent_code": "refund_status", "booking_ref": "TBOH-430115"}  # fmt: skip
    ticket = (await post(OWNER, "/tickets", NEW | asked))["id"]
    await post(OWNER, f"/tickets/{ticket}/messages", {"kind": "public", "body": f"{SECRET}?"})
    await post(STAFF, f"/tickets/{ticket}/messages", {"kind": "internal", "body": f"{SECRET}, checking."})
    await post(STAFF, f"/tickets/{ticket}/route", {})
    escalated = await post(STAFF, f"/tickets/{ticket}/escalate", {"reason": SECRET, "to_user_id": "usr_esha"})
    await notify(["usr_esha"], "ticket.escalated", {"title": SECRET, "ticket_id": ticket})
    await insights_jobs._recompute({})
    await sla_jobs._evaluate({})
    theme = (await api.get(f"/tickets/{ticket}", headers=as_user(STAFF))).json()["theme_ids"][0]
    notified = (await api.get("/notifications", headers=as_user("esha"))).json()["items"]
    yield Victim(ticket, escalated["id"], theme, notified[0]["id"])


async def call(api: httpx.AsyncClient, user: str | None, name: str, victim: Victim) -> httpx.Response:
    method, path = name.split(" ")
    headers = (as_user(user) if user else {}) | {"Idempotency-Key": "outsider"}
    return await api.request(method, path.format(**victim._asdict()), json=ROUTES[name].body, headers=headers)


def tells(response: httpx.Response, victim: Victim) -> bool:
    asked = str(response.request.url.path)
    answer = response.text.replace(asked, "")  # a refusal repeats the address that was asked for
    return SECRET in answer or victim.ticket in answer or victim.escalation in answer


def test_every_endpoint_is_listed() -> None:
    from tests.integration.test_m2_contract import ENDPOINTS

    contract = {line.strip() for line in ENDPOINTS.replace("\n", "|").split("|") if line.strip()}
    listed = {name.replace("/views/triage", "/views/{view}") for name in ROUTES} | SEPARATE
    assert listed == {
        name.replace("_id}", "}")  # {ticket_id} -> {ticket}
        for name in contract
    }


async def test_outsiders_learn_and_change_nothing(api: httpx.AsyncClient, victim: Victim) -> None:
    async def state() -> list[Any]:
        paths = [f"/tickets/{victim.ticket}{part}" for part in ("", "/messages", "/timeline", "/routing")]
        answers = [(await api.get(path, headers=as_user(STAFF))).json() for path in paths]
        answers[0].pop("sla")  # minutes left
        return answers

    before = await state()
    for name, route in ROUTES.items():
        for user, status in zip(OUTSIDERS, (route.agency, route.supplier), strict=True):
            response = await call(api, user, name, victim)
            assert response.status_code == status, (name, user, response.text[:300])
            assert not tells(response, victim), (name, user)
    assert await state() == before


async def test_the_same_requests_do_show_the_ticket_to_staff(api: httpx.AsyncClient, victim: Victim) -> None:
    """Without this, the test above could pass because the ticket is nowhere to be found."""
    for name, route in ROUTES.items():
        if route.shown_to_staff:
            response = await call(api, STAFF, name, victim)
            assert response.status_code == 200, (name, response.text[:300])
            assert tells(response, victim), name


async def test_nothing_is_served_without_signing_in(api: httpx.AsyncClient, victim: Victim) -> None:
    for name in ROUTES.keys() - {"GET /health"}:
        assert (await call(api, None, name, victim)).status_code == 401, name
    assert (await api.get("/events/stream")).status_code == 401


async def test_a_foreign_ticket_looks_like_one_that_does_not_exist(api: httpx.AsyncClient, victim: Victim) -> None:
    answers = []
    for ticket_id in (victim.ticket, "tkt_01AAAAAAAAAAAAAAAAAAAAAAAA"):
        body = (await api.get(f"/tickets/{ticket_id}", headers=as_user("arjun_bnr"))).json()
        answers.append({key: value for key, value in body.items() if key not in ("instance", "trace_id")})
    assert answers[0] == answers[1]


async def test_no_filter_or_search_reaches_another_agency(api: httpx.AsyncClient, victim: Victim) -> None:
    ticket = (await api.get(f"/tickets/{victim.ticket}", headers=as_user(STAFF))).json()
    searches: list[dict[str, str]] = [
        {"q": SECRET}, {"q": ticket["ticket_number"]}, {"agency_id": "agy_flc"}, {"booking_ref": "TBOH-430115"},
        {"assignee_id": ticket["assignee_id"]}, {"theme_id": victim.theme, "q": SECRET},
    ]  # fmt: skip
    for params in searches:
        found = (await api.get("/tickets", params=params, headers=as_user(STAFF))).json()["items"]
        assert victim.ticket in [item["id"] for item in found], params
        for user in OUTSIDERS:
            items = (await api.get("/tickets", params=params, headers=as_user(user))).json()["items"]
            assert {item["agency_id"] for item in items} <= {"agy_bnr"}, (params, user)


async def test_a_look_alike_ticket_is_not_linked_across_agencies(api: httpx.AsyncClient, victim: Victim) -> None:
    """Same text, and the same request key as the other agency used."""
    body = NEW | {"title": f"Refund delay, {SECRET}", "description": f"{SECRET}: the refund is late."}
    mine = body | {"agency_id": "agy_bnr", "requester_id": "usr_arjun_bnr"}
    for user, sent in ((OWNER, body), ("arjun_bnr", mine)):
        response = await api.post("/tickets", json=sent, headers=as_user(user) | {"Idempotency-Key": "same key"})
        assert response.status_code == 201, response.text
        assert response.json()["requester_id"] == sent["requester_id"]
        for ticket_id in (victim.ticket, response.json()["id"]):
            with tenancy.use(tenancy.system_principal(sent["agency_id"] if ticket_id != victim.ticket else "agy_flc")):
                await duplicates.find(ticket_id)
        created = (await api.get(f"/tickets/{response.json()['id']}", headers=as_user(STAFF))).json()
        linked = await api.get(f"/tickets/{created['id']}/linked", headers=as_user(STAFF))
        found = [item["ticket"]["id"] for item in linked.json()]
        assert (victim.ticket in found) == (user == OWNER), user  # its own agency's look-alike is found
        assert created["linked_count"] == len(found)


async def test_another_agencys_booking_looks_like_one_that_does_not_exist(
    api: httpx.AsyncClient, victim: Victim
) -> None:
    """Falcon Crest itself could attach it: the victim ticket has it."""
    answers = []
    for booking_ref in ("TBOH-430115", "TBOH-999999"):
        body = NEW | {"agency_id": "agy_bnr", "requester_id": "usr_arjun_bnr", "booking_ref": booking_ref}
        headers = as_user("arjun_bnr") | {"Idempotency-Key": booking_ref}
        response = await api.post("/tickets", json=body, headers=headers)
        assert response.status_code == 422
        answers.append(response.json()["errors"])
    assert answers[0] == answers[1]


@pytest.mark.parametrize("last_event", [False, True], ids=["live", "after reconnecting"])
async def test_the_live_stream_carries_only_ones_own_events(
    api: httpx.AsyncClient, victim: Victim, last_event: bool
) -> None:
    async with db.session() as session:
        query = text("SELECT id FROM platform.outbox_event WHERE subject = :ticket ORDER BY time, id LIMIT 1")
        first = await session.scalar(query, {"ticket": victim.ticket})
    received: dict[str, list[EventEnvelope]] = {}

    async def follow(user: str) -> None:
        received[user] = []
        async for event in stream.follow(DEMO_PRINCIPALS[user], first if last_event else None):
            received[user].append(event)

    async with asyncio.TaskGroup() as group:
        followers = [group.create_task(follow(user)) for user in (OWNER, STAFF, *OUTSIDERS)]
        await asyncio.sleep(0.2)
        for kind, body in (("public", f"{SECRET}!"), ("internal", f"{SECRET}, internally")):
            sent = await api.post(
                f"/tickets/{victim.ticket}/messages",
                json={"kind": kind, "body": body},
                headers=as_user(STAFF) | {"Idempotency-Key": f"stream {kind}"},
            )
            assert sent.status_code == 201
        while await events.relay_once():
            pass
        await asyncio.sleep(0.2)
        for follower in followers:
            follower.cancel()
    about = {user: [event for event in got if event.agency_id == "agy_flc"] for user, got in received.items()}
    assert about[OWNER] and len(about[STAFF]) > len(about[OWNER])
    assert "internal" not in [event.data.get("kind") for event in about[OWNER]]
    assert about["arjun_bnr"] == []
    assert received["sup_azure"] == []


async def _tables() -> dict[str, tuple[bool, bool]]:
    """Table -> (has an agency column, is protected by row-level security)."""
    query = text(
        """
        SELECT n.nspname || '.' || c.relname AS name, c.relrowsecurity,
            EXISTS (SELECT FROM pg_attribute a WHERE a.attrelid = c.oid AND a.attname = 'agency_id') AS has_agency
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relkind = 'r' AND n.nspname = ANY(:schemas)
        """
    )
    async with db.session() as session:
        rows = (await session.execute(query, {"schemas": list(SCHEMAS)})).all()
    return {row.name: (row.has_agency, row.relrowsecurity) for row in rows}


async def test_every_table_is_protected_or_known_to_be_shared(victim: Victim) -> None:
    open_tables = {name for name, (_, protected) in (await _tables()).items() if not protected}
    assert open_tables == SHARED.keys()


async def test_postgres_itself_hides_the_rows(victim: Victim) -> None:
    """Plain SQL, so only row-level security stands in the way."""
    await load_demo_tickets(archive_rows=8)
    tables = [name for name, (has_agency, protected) in (await _tables()).items() if has_agency and protected]

    async def rows(user: str, table: str) -> int:
        with tenancy.use(DEMO_PRINCIPALS[user]):
            async with db.session() as session:
                query = text(f"SELECT count(*) FROM {table} WHERE agency_id = 'agy_flc'")
                return int(await session.scalar(query) or 0)

    filled = [table for table in tables if await rows(STAFF, table)]
    expected = """cases.ticket cases.ticket_message cases.ticket_archive cases.timeline_event cases.escalation
        routing.routing_decision insights.ticket_theme sla.sla_clock"""
    assert set(expected.split()) <= set(filled)
    for table in tables:
        for user in OUTSIDERS:
            assert await rows(user, table) == 0, (table, user)
    with tenancy.use(DEMO_PRINCIPALS["arjun_bnr"]):
        async with db.session() as session:
            for statement in ("UPDATE cases.ticket SET title = 'x'", "DELETE FROM cases.ticket"):
                done = await session.execute(text(f"{statement} WHERE id = :id"), {"id": victim.ticket})
                assert done.rowcount == 0, statement  # type: ignore[attr-defined]
    with tenancy.use(DEMO_PRINCIPALS[STAFF]):
        async with db.session() as session:
            await session.execute(text("DELETE FROM cases.ticket_archive"))
