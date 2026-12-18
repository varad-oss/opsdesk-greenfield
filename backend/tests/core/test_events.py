import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import text

from opsdesk.core import db, events, tenancy
from opsdesk.core.events import EventEnvelope
from opsdesk.core.time import frozen, now
from opsdesk.core.types import ActorRef

ACTOR = ActorRef(type="system", display_name="Test")


@pytest.fixture
async def received(migrated_db: None, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[list[EventEnvelope]]:
    seen: list[EventEnvelope] = []

    async def record(envelope: EventEnvelope) -> None:
        assert tenancy.current().agency_id == envelope.agency_id
        seen.append(envelope)

    monkeypatch.setattr(events, "_subscriptions", [])
    with frozen(now() + timedelta(days=1)):  # events other tests left behind
        while await events.relay_once():
            pass
    events.subscribe("cases.ticket.*", record)
    events.subscribe("cases.ticket.*", record)  # registering twice has no effect
    yield seen
    await db.dispose_engine()


async def publish(subject: str = "tkt_x", **data: Any) -> EventEnvelope:
    async with db.session() as session:
        return await events.publish(session, "cases.ticket.created", subject, "agy_mns", ACTOR, data)


async def stored(event_id: str) -> Any:
    async with db.session() as session:
        query = text("SELECT * FROM platform.outbox_event WHERE id = :id")
        return (await session.execute(query, {"id": event_id})).one_or_none()


async def test_the_relay_delivers_a_committed_event_once(received: list[EventEnvelope]) -> None:
    event = await publish(a=1)
    assert received == []
    assert await events.relay_once()
    assert received == [event]
    assert (await stored(event.id)).delivered_at is not None
    assert not await events.relay_once()
    assert received == [event]


async def test_a_rolled_back_transaction_publishes_nothing(received: list[EventEnvelope]) -> None:
    with pytest.raises(RuntimeError, match="abort"):
        async with db.session() as session:
            event = await events.publish(session, "cases.ticket.created", "tkt_x", "agy_mns", ACTOR, {})
            raise RuntimeError("abort")
    assert not await events.relay_once()
    assert received == []
    assert await stored(event.id) is None


async def test_an_event_is_delivered_again_when_the_process_dies_midway(received: list[EventEnvelope]) -> None:
    started = asyncio.Event()

    async def hang(_: EventEnvelope) -> None:
        started.set()
        await asyncio.sleep(60)

    events.subscribe("cases.ticket.created", hang)
    event = await publish()
    relay = asyncio.create_task(events.relay_once())
    await asyncio.wait_for(started.wait(), 5)
    relay.cancel()
    await asyncio.gather(relay, return_exceptions=True)
    assert (await stored(event.id)).delivered_at is None
    events._subscriptions.pop()

    assert not await events.relay_once()  # still reserved by the dead process
    with frozen(now() + events.LEASE + timedelta(seconds=1)):
        assert await events.relay_once()
    assert received == [event, event]  # at least once: handlers dedupe on event.id
    assert (await stored(event.id)).delivered_at is not None


async def test_only_the_handler_that_failed_is_retried(received: list[EventEnvelope]) -> None:
    attempts: list[str] = []

    async def flaky(envelope: EventEnvelope) -> None:
        attempts.append(envelope.id)
        if len(attempts) == 1:
            raise RuntimeError("handler failure")

    events.subscribe("cases.*", flaky)
    event = await publish()
    await events.relay_once()
    assert (await stored(event.id)).delivered_at is None
    assert not await events.relay_once()  # waits before trying again
    with frozen(now() + timedelta(minutes=1)):
        await events.relay_once()
    assert attempts == [event.id, event.id]
    assert received == [event]
    assert (await stored(event.id)).delivered_at is not None


async def test_a_handler_that_always_fails_is_given_up_and_blocks_nobody(received: list[EventEnvelope]) -> None:
    async def broken(envelope: EventEnvelope) -> None:
        if envelope.data.get("bad"):
            raise RuntimeError("handler failure")

    events.subscribe("cases.ticket.*", broken)
    bad, good = await publish(bad=True), await publish("tkt_y")
    for hours in range(events.MAX_ATTEMPTS + 2):
        with frozen(now() + timedelta(hours=hours)):
            await events.relay_once()
    assert received == [bad, good]
    row = await stored(bad.id)
    assert (row.attempts, row.delivered_at) == (events.MAX_ATTEMPTS, None)
    assert row.failed_at is not None
    assert "handler failure" in row.last_error


async def test_two_relays_share_the_work(received: list[EventEnvelope]) -> None:
    sent = {(await publish(f"tkt_{n}")).id for n in range(30)}
    while any(await asyncio.gather(events.relay_once(), events.relay_once())):
        pass
    assert len(received) == 30
    assert {e.id for e in received} == sent


async def test_events_about_one_thing_arrive_in_order(received: list[EventEnvelope]) -> None:
    sent = [await publish(n=n) for n in range(5)]
    await events.relay_once()
    assert received == sent
