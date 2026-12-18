"""Events this module emits, and the events it listens to (contract §10). Published from M2-13."""

from opsdesk.core.events import EventPayload, Handler


class ThemesRecomputed(EventPayload):
    event_type = "insights.themes.recomputed"

    theme_ids: list[str]


EVENTS: list[type[EventPayload]] = [ThemesRecomputed]
SUBSCRIPTIONS: list[tuple[str, Handler]] = []
