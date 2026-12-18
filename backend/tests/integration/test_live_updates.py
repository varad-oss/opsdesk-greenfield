"""Ticket change -> outbox -> relay -> subscriber and live stream, with the app's own background loops running."""

import asyncio
import json
from typing import Any

import httpx
import pytest

from opsdesk.core import events, jobs
from opsdesk.core.config import get_settings
from opsdesk.core.events import EventEnvelope
from opsdesk.core.jobs import JobSpec
from opsdesk.core.testing import as_user, until
from opsdesk.main import create_app
from opsdesk.platform.public import enqueue_job

PATH = "/api/v1/events/stream"


async def test_a_new_ticket_reaches_a_subscriber_a_job_and_an_open_browser(
    demo_world: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "background_loops", True)
    app = create_app()
    handled: asyncio.Queue[EventEnvelope] = asyncio.Queue()
    worked: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    monkeypatch.setattr(events, "_subscriptions", [("cases.ticket.created", handled.put)])
    monkeypatch.setattr(jobs, "_registry", {"test.e2e": JobSpec(kind="test.e2e", handler=worked.put)})
    chunks: asyncio.Queue[str] = asyncio.Queue()

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.body":
            await chunks.put(message["body"].decode())

    async def receive() -> dict[str, Any]:
        await asyncio.sleep(60)
        return {"type": "http.disconnect"}

    headers = [(k.lower().encode(), v.encode()) for k, v in as_user("anita").items()]
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http",
             "path": PATH, "raw_path": PATH.encode(), "query_string": b"", "server": ("test", 80),
             "client": ("t", 1), "headers": headers}  # fmt: skip
    async with app.router.lifespan_context(app):
        browser = asyncio.create_task(app(scope, receive, send))
        await until(lambda: events._listeners)
        body = {"agency_id": "agy_mns", "requester_id": "usr_priya_mns", "title": "Live", "description": "x",
                "created_via": "portal"}  # fmt: skip
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test/api/v1") as api:
            created = await api.post("/tickets", json=body, headers=as_user("priya_mns") | {"Idempotency-Key": "live"})
        assert created.status_code == 201
        ticket_id = created.json()["id"]

        async def in_browser() -> dict[str, Any]:
            text = ""
            while ticket_id not in text or not text.endswith("\r\n\r\n"):
                text += await chunks.get()
            block = next(b for b in text.split("\r\n\r\n") if ticket_id in b)
            return dict(line.split(": ", 1) for line in block.splitlines())

        shown = await asyncio.wait_for(in_browser(), 5)
        assert shown["event"] == "cases.ticket.created"
        assert json.loads(shown["data"])["id"] == shown["id"]
        assert (await asyncio.wait_for(_for(ticket_id, handled), 5)).id == shown["id"]
        await enqueue_job("test.e2e", {"ticket_id": ticket_id})
        assert await asyncio.wait_for(worked.get(), 5) == {"ticket_id": ticket_id}
        browser.cancel()
        await asyncio.gather(browser, return_exceptions=True)


async def _for(subject: str, queue: asyncio.Queue[EventEnvelope]) -> EventEnvelope:
    while (event := await queue.get()).subject != subject:
        pass
    return event
