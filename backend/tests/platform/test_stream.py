"""Who receives which live event, and what happens after a lost connection (contract §9.1, §10.1)."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import suppress
from datetime import timedelta
from typing import Any

import pytest

from opsdesk.core import db, events
from opsdesk.core.events import EventEnvelope
from opsdesk.core.testing import DEMO_PRINCIPALS
from opsdesk.core.time import frozen, now
from opsdesk.core.types import ActorRef
from opsdesk.platform import public, stream

ACTOR = ActorRef(type="system", display_name="Test")


@pytest.fixture(autouse=True)
async def quiet_outbox(migrated_db: None, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    monkeypatch.setattr(events, "_subscriptions", [])
    # Later than any retry, so that events an earlier test's server left unfinished are cleared too.
    with frozen(now() + timedelta(hours=1)):
        while await events.relay_once():
            pass
    yield
    await db.dispose_engine()


async def send(type: str = "cases.ticket.created", agency: str | None = "agy_mns", **data: Any) -> EventEnvelope:
    async with db.session() as session:
        return await events.publish(session, type, "tkt_x", agency, ACTOR, data)


class Listener:
    def __init__(self, user: str, last_event_id: str | None = None) -> None:
        self.got: list[str] = []
        self.task = asyncio.create_task(self._run(user, last_event_id))

    async def _run(self, user: str, last_event_id: str | None) -> None:
        async for event in stream.follow(DEMO_PRINCIPALS[user], last_event_id):
            self.got.append(event.id)

    async def close(self) -> list[str]:
        await asyncio.sleep(0.1)
        self.task.cancel()
        with suppress(asyncio.CancelledError):
            await self.task
        return self.got


async def listen(*users: str, last_event_id: str | None = None) -> list[Listener]:
    listeners = [Listener(user, last_event_id) for user in users]
    await asyncio.sleep(0.1)
    return listeners


async def test_people_receive_only_what_they_may_see() -> None:
    users = ("anita", "priya_mns", "arjun_bnr", "sup_azure")
    listeners = await listen(*users)
    created = await send()
    reply = await send("cases.message.added", kind="public")
    note = await send("cases.message.added", kind="internal")
    supplier_chat = await send("supply.side_message.added")
    approval = await send("transactions.approval.requested")
    themes = await send("insights.themes.recomputed", None)
    await events.relay_once()
    got = dict(zip(users, [await listener.close() for listener in listeners], strict=True))
    assert got["anita"] == [e.id for e in (created, reply, note, supplier_chat, approval, themes)]
    assert got["priya_mns"] == [created.id, reply.id]
    assert got["arjun_bnr"] == []
    assert got["sup_azure"] == []


async def test_only_the_person_it_is_for_hears_of_a_notification() -> None:
    users = ("anita", "omar", "priya_mns", "arjun_bnr", "sup_azure")
    listeners = await listen(*users)
    await public.notify(["usr_anita", "usr_priya_mns"], "test.done", {"title": "Hello"})
    await events.relay_once()
    got = dict(zip(users, [len(await listener.close()) for listener in listeners], strict=True))
    assert got == {"anita": 1, "omar": 0, "priya_mns": 1, "arjun_bnr": 0, "sup_azure": 0}


async def test_a_reconnecting_client_gets_what_it_missed() -> None:
    seen, missed, foreign = await send(), await send(), await send(agency="agy_bnr")
    for event in (seen, missed, foreign):
        assert event
        await events.relay_once()
    [staff, agency] = await listen("anita", "priya_mns", last_event_id=seen.id)
    live = await send()
    await events.relay_once()
    staff_got, agency_got = await staff.close(), await agency.close()
    assert set(staff_got) >= {missed.id, foreign.id, live.id}
    assert foreign.id not in agency_got
    assert set(agency_got) >= {missed.id, live.id}
    assert len(agency_got) == len(set(agency_got))


async def test_an_unknown_last_event_id_replays_nothing() -> None:
    await send()
    await events.relay_once()
    [listener] = await listen("anita", last_event_id="evt_unknown")
    assert await listener.close() == []


async def test_a_retried_handler_does_not_repeat_the_live_event() -> None:
    async def broken(_: EventEnvelope) -> None:
        raise RuntimeError("handler failure")

    events.subscribe("cases.*", broken)
    [listener] = await listen("anita")
    event = await send()
    await events.relay_once()
    with frozen(now() + timedelta(minutes=5)):
        assert await events.relay_once()
    assert await listener.close() == [event.id]


async def test_a_client_that_cannot_keep_up_is_disconnected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stream, "QUEUE_SIZE", 2)
    follower = stream.follow(DEMO_PRINCIPALS["anita"], None)
    first = asyncio.ensure_future(anext(follower))
    await asyncio.sleep(0.05)
    for _ in range(6):
        await send()
    await events.relay_once()
    got = [await first] + [event async for event in follower]  # ends instead of waiting for more
    assert len(got) <= 3


async def test_streams_end_so_that_the_sign_in_is_checked_again(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stream, "MAX_STREAM_S", 0.1)
    assert [event async for event in stream.follow(DEMO_PRINCIPALS["anita"], None)] == []
    assert not events._listeners
