"""In-memory agent state behind the I0/I1 stubs, and helpers for other modules' tests.

shortcut: process memory, lost on restart; the agent tables take over with the orchestrator (M1-05).
Other modules may use `store().add_brief(...)` to arrange a hand-off brief for a ticket in their tests,
and `store.cache_clear()` to reset.
"""

from dataclasses import dataclass, field
from functools import lru_cache

from opsdesk.agent.canned import CannedRun
from opsdesk.agent.events import AgentStreamEvent
from opsdesk.agent.schemas import AgentSession, FollowUp, HandoffBrief, MessageAccepted


@dataclass
class SessionState:
    session: AgentSession
    runs: list[CannedRun] = field(default_factory=list)
    events: list[AgentStreamEvent] = field(default_factory=list)


@dataclass
class AgentStore:
    sessions: dict[str, SessionState] = field(default_factory=dict)
    runs: dict[str, CannedRun] = field(default_factory=dict)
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
