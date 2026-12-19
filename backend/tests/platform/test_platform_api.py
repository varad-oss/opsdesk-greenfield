import asyncio
import hashlib
import json
from typing import Any

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from opsdesk.core import db, tenancy
from opsdesk.core.testing import DEMO_PRINCIPALS, as_user
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef
from opsdesk.main import create_app
from opsdesk.platform import public


async def test_audited_actions_can_be_found(api: httpx.AsyncClient) -> None:
    actor = ActorRef.from_principal(DEMO_PRINCIPALS["anita"])
    with tenancy.use(DEMO_PRINCIPALS["anita"]):
        await public.audit("ticket.assigned", "ticket", "tkt_audit01", {"to": "usr_omar"}, actor)
    found = (await api.get("/audit", params={"entity_id": "tkt_audit01"}, headers=as_user("vikram"))).json()["items"]
    assert [(e["action"], e["actor"]["id"]) for e in found] == [("ticket.assigned", "usr_anita")]
    assert len(found[0]["data_hash"]) == 64
    assert (await api.get("/audit", headers=as_user("anita"))).status_code == 403


async def audit(entity_id: str, user: str = "anita", **data: Any) -> None:
    principal = DEMO_PRINCIPALS[user]
    with tenancy.use(principal):
        await public.audit("test.done", "ticket", entity_id, data, ActorRef.from_principal(principal))


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE platform.audit_event SET action = 'x'",
        "DELETE FROM platform.audit_event",
        "TRUNCATE platform.audit_event",
    ],
)
async def test_the_app_cannot_change_the_audit_log(migrated_db: None, statement: str) -> None:
    await audit("tkt_frozen")
    with tenancy.use(DEMO_PRINCIPALS["vikram"]), pytest.raises(ProgrammingError, match="permission denied"):
        async with db.session() as session:
            await session.execute(text(statement))
    await db.dispose_engine()


async def test_only_staff_can_read_audit_rows_and_nobody_can_write_for_another_agency(migrated_db: None) -> None:
    await audit("tkt_private", "priya_mns")
    for user, expected in (("priya_mns", 0), ("arjun_bnr", 0), ("sup_azure", 0), ("vikram", 1)):
        with tenancy.use(DEMO_PRINCIPALS[user]):
            assert len(await public.list_audit("ticket", "tkt_private", None, None)) == expected, user
    forged = text(
        "INSERT INTO platform.audit_event (id, at, actor, action, entity_type, entity_id, agency_id, data, data_hash) "
        "VALUES ('aud_forged', now(), '{}', 'x', 'x', 'x', 'agy_bnr', '{}', 'x')"
    )
    with tenancy.use(DEMO_PRINCIPALS["priya_mns"]), pytest.raises(ProgrammingError, match="row-level security"):
        async with db.session() as session:
            await session.execute(forged)
    await db.dispose_engine()


async def test_the_hash_can_be_checked_against_the_stored_data(migrated_db: None) -> None:
    await audit("tkt_hash", when=now(), amount=18400, names=["Zoë"], ratio=0.5)
    with tenancy.use(DEMO_PRINCIPALS["vikram"]):
        [event] = await public.list_audit("ticket", "tkt_hash", None, None)
    canonical = json.dumps(event.data, sort_keys=True, separators=(",", ":"))
    assert event.data_hash == hashlib.sha256(canonical.encode()).hexdigest()
    await db.dispose_engine()


async def test_audit_filters_and_pages(api: httpx.AsyncClient) -> None:
    for n in range(5):
        await audit("tkt_pages", "anita" if n % 2 else "omar", n=n)
    seen: list[int] = []
    cursor = None
    while True:
        params = {"entity_id": "tkt_pages", "limit": 2} | ({"cursor": cursor} if cursor else {})
        page = (await api.get("/audit", params=params, headers=as_user("admin"))).json()
        seen += [e["data"]["n"] for e in page["items"]]
        if not (cursor := page["next_cursor"]):
            break
    assert seen == [4, 3, 2, 1, 0]
    query = {"entity_id": "tkt_pages", "actor_id": "usr_anita"}
    assert len((await api.get("/audit", params=query, headers=as_user("admin"))).json()["items"]) == 2
    late = {"entity_id": "tkt_pages", "since": "2100-01-01T00:00:00Z"}
    assert (await api.get("/audit", params=late, headers=as_user("admin"))).json()["items"] == []


async def test_notifications_belong_to_one_user(api: httpx.AsyncClient) -> None:
    await public.notify(["usr_anita"], "ticket.assigned", {"title": "New ticket", "ticket_id": "tkt_11007"})
    mine = (await api.get("/notifications", headers=as_user("anita"))).json()["items"]
    assert mine[0]["title"] == "New ticket"
    assert mine[0]["id"] not in [
        n["id"] for n in (await api.get("/notifications", headers=as_user("omar"))).json()["items"]
    ]
    url = f"/notifications/{mine[0]['id']}/read"
    assert (await api.post(url, headers=as_user("omar"))).status_code == 404
    assert (await api.post(url, headers=as_user("anita"))).json()["read_at"]


@pytest.mark.parametrize(("user", "status"), [("priya_mns", 200), (None, 401)])
async def test_the_event_stream_opens_only_for_signed_in_users(user: str | None, status: int) -> None:
    """Raw ASGI, because the stream never ends and the test client waits for the whole response."""
    headers = as_user(user) if user else {}
    started: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.start" and not started.done():
            started.set_result(message)

    async def receive() -> dict[str, Any]:
        await asyncio.sleep(60)
        return {"type": "http.disconnect"}

    path = "/api/v1/events/stream"
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": b"", "server": ("test", 80), "client": ("t", 1),
             "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()]}  # fmt: skip
    request = asyncio.create_task(create_app()(scope, receive, send))
    message = await asyncio.wait_for(started, 5)
    request.cancel()
    await asyncio.gather(request, return_exceptions=True)
    assert message["status"] == status
    content_type = dict(message["headers"])[b"content-type"]
    assert content_type.startswith(b"text/event-stream" if status == 200 else b"application/problem+json")
