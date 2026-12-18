"""Domain events (contract §10).

publish() writes to the outbox inside the caller's transaction. The relay then delivers each event at least once to
the subscribers and to the open live streams of this process.

- Handlers must be idempotent: after a crash an event is delivered again. Dedupe on event.id.
- Handlers must be quick (HANDLER_TIMEOUT_S). Longer work belongs in a job.
- Events with the same subject arrive in order, except that an event being retried does not hold up later ones.
"""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from datetime import timedelta
from fnmatch import fnmatchcase
from itertools import groupby
from typing import Any, ClassVar

import structlog
from pydantic import BaseModel, ConfigDict
from sqlalchemy import DateTime, Integer, Row, String, case, column, insert, select, table, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.core import db, tenancy
from opsdesk.core.background import Poller
from opsdesk.core.ids import new_id
from opsdesk.core.time import UtcDatetime, now
from opsdesk.core.tracing import current_trace_id, start_trace
from opsdesk.core.types import ActorRef

log = structlog.get_logger(__name__)


class EventPayload(BaseModel):
    """Base of every module's event payloads: class TicketCreated(EventPayload): event_type = "cases.ticket.created" """

    model_config = ConfigDict(extra="forbid")
    event_type: ClassVar[str]


class EventEnvelope(BaseModel):
    id: str
    type: str
    schema_version: int = 1
    source: str
    subject: str
    agency_id: str | None = None
    actor: ActorRef
    time: UtcDatetime
    trace_id: str | None = None
    data: dict[str, Any]


Handler = Callable[[EventEnvelope], Awaitable[None]]
Listener = Callable[[EventEnvelope], None]
_subscriptions: list[tuple[str, Handler]] = []
_listeners: set[Listener] = set()  # open live streams; they get every event and must not block

BATCH = 20
HANDLER_TIMEOUT_S = 10.0
LEASE = timedelta(minutes=2)  # a relay that does not finish an event in this time is taken for dead
MAX_ATTEMPTS = 8
MAX_WAIT = timedelta(minutes=10)

# Core writes the outbox without importing the platform module that owns the table.
_outbox = table(
    "outbox_event",
    column("id", String),
    column("type", String),
    column("schema_version", Integer),
    column("source", String),
    column("subject", String),
    column("agency_id", String),
    column("actor", JSONB),
    column("time", DateTime(timezone=True)),
    column("trace_id", String),
    column("data", JSONB),
    column("relayed_at", DateTime(timezone=True)),
    column("attempts", Integer),
    column("next_attempt_at", DateTime(timezone=True)),
    column("handled_by", JSONB),
    column("last_error", String),
    column("delivered_at", DateTime(timezone=True)),
    column("failed_at", DateTime(timezone=True)),
    schema="platform",
)


def subscribe(pattern: str, handler: Handler) -> None:
    """Register a handler for event types matching a pattern such as "supply.waiver.*"."""
    if (pattern, handler) not in _subscriptions:
        _subscriptions.append((pattern, handler))


async def publish(
    session: AsyncSession,
    type: str,
    subject: str,
    agency_id: str | None,
    actor: ActorRef,
    data: EventPayload | dict[str, Any],
) -> EventEnvelope:
    if type.count(".") != 2:
        raise ValueError(f"event type must be <module>.<entity>.<verb_past>, got {type!r}")
    if isinstance(data, EventPayload):
        if data.event_type != type:
            raise ValueError(f"payload is for {data.event_type!r}, not {type!r}")
        data = data.model_dump(mode="json", by_alias=True)
    envelope = EventEnvelope(
        id=new_id("evt"),
        type=type,
        source=type.split(".", 1)[0],
        subject=subject,
        agency_id=agency_id,
        actor=actor,
        time=now(),
        trace_id=current_trace_id(),
        data=data,
    )
    row = envelope.model_dump(mode="json") | {
        "time": envelope.time,
        "attempts": 0,
        "next_attempt_at": envelope.time,
        "handled_by": [],
    }
    await session.execute(insert(_outbox).values(**row))
    session.info[db.PUBLISHED] = True  # wakes the relay after the commit
    return envelope


async def relay_once() -> bool:
    """Deliver the events that are due. Returns False when there were none."""
    rows = await _claim()
    envelopes = {row.id: _envelope(row) for row in rows}
    for row in rows:
        if row.last_error is None:  # a retry is for the handlers that failed, not for the streams
            for listener in list(_listeners):
                listener(envelopes[row.id])
    by_subject = [list(group) for _, group in groupby(sorted(rows, key=_subject), key=_subject)]
    await asyncio.gather(*(_deliver(group, envelopes) for group in by_subject))
    return bool(rows)


def _subject(row: Row[Any]) -> str:
    return str(row.subject)


def _envelope(row: Row[Any]) -> EventEnvelope:
    return EventEnvelope.model_validate(row, from_attributes=True)


async def _claim() -> Sequence[Row[Any]]:
    """Reserve due events for this relay. Uncommitted work is never held while handlers run."""
    c, at = _outbox.c, now()
    due = (
        select(c.id)
        .where(c.delivered_at.is_(None), c.failed_at.is_(None), c.next_attempt_at <= at)
        .order_by(c.time, c.id)
        .limit(BATCH)
        .with_for_update(skip_locked=True)
        .cte("due")
    )
    claim = (
        update(_outbox)
        .where(c.id == due.c.id)
        .values(
            attempts=c.attempts + 1,
            next_attempt_at=at + LEASE,
            relayed_at=case((c.last_error.is_(None), at), else_=c.relayed_at),
        )
        .returning(*c)
    )
    async with db.session() as session:
        rows = (await session.execute(claim)).all()
    return sorted(rows, key=lambda row: (row.time, row.id))


async def _deliver(rows: Sequence[Row[Any]], envelopes: dict[str, EventEnvelope]) -> None:
    for row in rows:
        envelope = envelopes[row.id]
        start_trace(envelope.trace_id)
        handled, error = await _call_handlers(envelope, row.handled_by)
        values: dict[str, Any] = {"handled_by": handled}
        if error is None:
            values["delivered_at"] = now()
        else:
            values["last_error"] = error
            values["next_attempt_at"] = now() + min(timedelta(seconds=5) * 2 ** (row.attempts - 1), MAX_WAIT)
            if row.attempts >= MAX_ATTEMPTS:
                values["failed_at"] = now()
                log.error("event_given_up", event_id=envelope.id, event_type=envelope.type, error=error)
        mine = [_outbox.c.id == row.id, _outbox.c.attempts == row.attempts]  # not if another relay took over
        async with db.session() as session:
            await session.execute(update(_outbox).where(*mine).values(**values))


async def _call_handlers(envelope: EventEnvelope, handled: list[str]) -> tuple[list[str], str | None]:
    """Returns the names of the handlers that are done, and the last error."""
    handled, error = list(handled), None
    matching = {_name(h): h for pattern, h in _subscriptions if fnmatchcase(envelope.type, pattern)}
    for name, handler in matching.items():
        if name in handled:
            continue
        try:
            with tenancy.use(tenancy.system_principal(envelope.agency_id)):
                async with asyncio.timeout(HANDLER_TIMEOUT_S):
                    await handler(envelope)
        except Exception as exc:
            log.exception("event_handler_failed", event_id=envelope.id, event_type=envelope.type, handler=name)
            error = f"{name}: {type(exc).__name__}: {exc}"[:500].replace("\x00", "")
        else:
            handled.append(name)
    return handled, error


def _name(handler: Handler) -> str:
    return f"{getattr(handler, '__module__', '')}.{getattr(handler, '__qualname__', repr(handler))}"


def listen(listener: Listener) -> Callable[[], None]:
    """Receive every event this process relays, for live streams. Returns the function that stops it."""
    _listeners.add(listener)
    return lambda: _listeners.discard(listener)


async def events_since(event_id: str, limit: int) -> list[EventEnvelope]:
    """Events relayed with or after the given one, oldest first. Empty when the event is unknown."""
    c = _outbox.c
    since = select(c.relayed_at).where(c.id == event_id).scalar_subquery()
    query = select(_outbox).where(c.relayed_at >= since, c.id != event_id).order_by(c.relayed_at, c.time, c.id)
    async with db.session() as session:
        return [_envelope(row) for row in (await session.execute(query.limit(limit))).all()]


relay = Poller("event_relay", relay_once)
