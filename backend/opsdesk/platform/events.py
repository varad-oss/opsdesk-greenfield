"""Events this module emits, and the events it listens to (contract §10)."""

from opsdesk.core.events import EventPayload, Handler


class NotificationCreated(EventPayload):
    """Only the person it is for receives this on the live stream."""

    event_type = "platform.notification.created"

    notification_id: str
    user_id: str


EVENTS: list[type[EventPayload]] = [NotificationCreated]
SUBSCRIPTIONS: list[tuple[str, Handler]] = []
