"""In-memory test helpers for agent stubs (follow-ups, tool idempotency, message idempotency).

Tests call `store.cache_clear()` to reset.
"""

from dataclasses import dataclass, field
from functools import lru_cache

from opsdesk.agent.schemas import FollowUp, HandoffBrief, MessageAccepted


@dataclass
class AgentStore:
    # Idempotency: (user id, scope, key) -> first result
    accepted_messages: dict[tuple[str, str, str], MessageAccepted] = field(default_factory=dict)
    follow_ups: dict[tuple[str, str], FollowUp] = field(default_factory=dict)
    tool_briefs: dict[tuple[str, str], HandoffBrief] = field(default_factory=dict)


@lru_cache
def store() -> AgentStore:
    return AgentStore()
