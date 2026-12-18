"""Domain events (contract §10).

publish() writes to the outbox inside the caller's transaction. Until the relay job exists (M2-05),
subscribers are called in process right after commit. Either way handlers must be idempotent.
"""

from collections.abc import Awaitable, Callable
from fnmatch import fnmatchcase
from typing import Any, ClassVar

import structlog
from pydantic import BaseModel, ConfigDict
from sqlalchemy import DateTime, Integer, String, column, insert, table
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.core import tenancy
from opsdesk.core.ids import new_id
from opsdesk.core.time import UtcDatetime, now
from opsdesk.core.tracing import current_trace_id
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
_subscriptions: list[tuple[str, Handler]] = []
_PENDING = "opsdesk_pending_events"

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
    row = envelope.model_dump(mode="json") | {"time": envelope.time}
    await session.execute(insert(_outbox).values(**row))
    session.info.setdefault(_PENDING, []).append(envelope)
    return envelope


async def dispatch(envelope: EventEnvelope) -> None:
    """Deliver one event. A failing handler is logged and does not stop the others."""
    for pattern, handler in list(_subscriptions):
        if not fnmatchcase(envelope.type, pattern):
            continue
        try:
            with tenancy.use(tenancy.system_principal(envelope.agency_id)):
                await handler(envelope)
        except Exception:
            log.exception("event_handler_failed", event_id=envelope.id, event_type=envelope.type)


async def dispatch_pending(session: AsyncSession) -> None:
    for envelope in session.info.pop(_PENDING, []):
        await dispatch(envelope)
