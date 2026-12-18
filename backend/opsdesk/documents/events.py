"""Events this module emits, and the events it listens to (contract §10)."""

from opsdesk.core.events import EventPayload, Handler

EVENTS: list[type[EventPayload]] = []
SUBSCRIPTIONS: list[tuple[str, Handler]] = []
