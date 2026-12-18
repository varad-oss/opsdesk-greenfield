"""In-memory test helpers for agent stubs (follow-ups, arranged briefs, message idempotency).

Other modules may use `store().add_brief(...)` to arrange a hand-off brief for a ticket in their tests,
and `store.cache_clear()` to reset.
"""

from dataclasses import dataclass, field
from functools import lru_cache

from opsdesk.agent.schemas import FollowUp, HandoffBrief, MessageAccepted


@dataclass
class AgentStore:
    briefs: dict[str, HandoffBrief] = field(default_factory=dict)  # by ticket id
    # Idempotency: (user id, scope, key) -> first result
    accepted_messages: dict[tuple[str, str, str], MessageAccepted] = field(default_factory=dict)
    follow_ups: dict[tuple[str, str], FollowUp] = field(default_factory=dict)
    tool_briefs: dict[tuple[str, str], HandoffBrief] = field(default_factory=dict)

    def add_brief(self, brief: HandoffBrief) -> None:
        self.briefs[brief.ticket_id] = brief


@lru_cache
def store() -> AgentStore:
    return AgentStore()
