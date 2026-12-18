from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text

from opsdesk.core import db, events, tenancy
from opsdesk.core.events import EventEnvelope
from opsdesk.core.types import ActorRef

ACTOR = ActorRef(type="system", display_name="Test")


@pytest.fixture
async def received(migrated_db: None, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[list[EventEnvelope]]:
    seen: list[EventEnvelope] = []

    async def broken(envelope: EventEnvelope) -> None:
        raise RuntimeError("handler failure")

    async def record(envelope: EventEnvelope) -> None:
        assert tenancy.current().agency_id == envelope.agency_id
        seen.append(envelope)

    monkeypatch.setattr(events, "_subscriptions", [])
    events.subscribe("cases.ticket.*", broken)
    events.subscribe("cases.ticket.*", record)
    events.subscribe("cases.ticket.*", record)  # registering twice has no effect
    yield seen
    await db.dispose_engine()


async def stored(event_id: str) -> int:
    async with db.session() as session:
        query = text("SELECT count(*) FROM platform.outbox_event WHERE id = :id")
        return (await session.execute(query, {"id": event_id})).scalar_one()


async def test_events_are_stored_and_delivered_after_commit(received: list[EventEnvelope]) -> None:
    async with db.session() as session:
        event = await events.publish(session, "cases.ticket.created", "tkt_x", "agy_mns", ACTOR, {"a": 1})
        assert received == []
    assert received == [event]
    assert await stored(event.id) == 1


async def test_a_rolled_back_transaction_publishes_nothing(received: list[EventEnvelope]) -> None:
    with pytest.raises(RuntimeError, match="abort"):
        async with db.session() as session:
            event = await events.publish(session, "cases.ticket.created", "tkt_x", "agy_mns", ACTOR, {})
            raise RuntimeError("abort")
    assert received == []
    assert await stored(event.id) == 0
