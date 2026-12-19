"""The live event stream: which events a person may receive, and catching up after a lost connection."""

import asyncio
from collections.abc import AsyncIterator
from fnmatch import fnmatchcase

from opsdesk.core import events
from opsdesk.core.events import EventEnvelope
from opsdesk.core.tenancy import Principal
from opsdesk.platform.events import NotificationCreated

QUEUE_SIZE = 500
REPLAY_LIMIT = 1000
MAX_STREAM_S = 3600.0  # then the client reconnects, which checks its sign-in again

# What an agency may know about its own tickets and bookings. Side conversations with suppliers, approvals and the
# agent's internal runs are for staff.
AGENCY_EVENTS = (
    "cases.ticket.*",
    "cases.message.added",
    "transactions.operation.*",
    "transactions.consent.*",
    "travel.refund.*",
    "documents.document.*",
)


def visible(principal: Principal, event: EventEnvelope) -> bool:
    if event.type == NotificationCreated.event_type:
        return bool(principal.user_id == event.data["user_id"])
    if principal.is_staff:
        return True
    if principal.role != "agency_user" or event.agency_id is None or event.agency_id != principal.agency_id:
        return False  # events do not name a supplier, so suppliers receive none
    if event.type == "cases.message.added" and event.data.get("kind") != "public":
        return False
    return any(fnmatchcase(event.type, pattern) for pattern in AGENCY_EVENTS)


async def follow(principal: Principal, last_event_id: str | None) -> AsyncIterator[EventEnvelope]:
    """Events from now on, after those missed since last_event_id. The client may see one twice (same id).

    Ends when the client is too slow, when much was missed, or after MAX_STREAM_S. A client that reconnects with its
    last event id loses nothing."""
    queue: asyncio.Queue[EventEnvelope] = asyncio.Queue(QUEUE_SIZE)
    overflowed = False

    def receive(event: EventEnvelope) -> None:
        nonlocal overflowed
        if overflowed or not visible(principal, event):
            return
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            overflowed = True

    stop = events.listen(receive)  # before reading what was missed, so nothing falls in between
    try:
        replayed: set[str] = set()
        if last_event_id:
            missed = await events.events_since(last_event_id, REPLAY_LIMIT)
            for event in missed:
                if visible(principal, event):
                    replayed.add(event.id)
                    yield event
            if len(missed) == REPLAY_LIMIT:
                return
        clock = asyncio.get_running_loop().time
        ends_at = clock() + MAX_STREAM_S
        while not (overflowed and queue.empty()):
            try:
                event = await asyncio.wait_for(queue.get(), ends_at - clock())
            except TimeoutError:
                return
            if event.id not in replayed:
                yield event
    finally:
        stop()
