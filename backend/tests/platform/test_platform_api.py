import asyncio
from typing import Any

import httpx
import pytest

from opsdesk.core import tenancy
from opsdesk.core.testing import DEMO_PRINCIPALS, as_user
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


async def test_enqueue_is_idempotent_per_key() -> None:
    first = await public.enqueue_job("insights.recompute", {}, idempotency_key="k")
    assert first == await public.enqueue_job("insights.recompute", {}, idempotency_key="k")
    assert first != await public.enqueue_job("insights.recompute", {})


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
