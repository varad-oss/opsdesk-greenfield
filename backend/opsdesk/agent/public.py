"""Facade other modules may import (contract §11.1, §12)."""

from opsdesk.agent.schemas import (
    AgentMessage,
    AgentRun,
    AgentSession,
    AgentStep,
    CaseIssue,
    ConsentRequest,
    EvalSummary,
    Finding,
    FollowUp,
    HandoffBrief,
    ResolutionOption,
)
from opsdesk.agent.testing import store
from opsdesk.core.events import EventEnvelope
from opsdesk.core.tools import SideEffect, ToolContext, ToolResult, ToolSpec

__all__ = [
    "AgentMessage",
    "AgentRun",
    "AgentSession",
    "AgentStep",
    "CaseIssue",
    "ConsentRequest",
    "EvalSummary",
    "Finding",
    "FollowUp",
    "HandoffBrief",
    "ResolutionOption",
    "SideEffect",
    "ToolContext",
    "ToolResult",
    "ToolSpec",
    "get_brief",
    "resume_on_event",
]


async def get_brief(ticket_id: str) -> HandoffBrief | None:
    """The latest hand-off brief for a ticket, or None."""
    return store().briefs.get(ticket_id)


async def resume_on_event(event: EventEnvelope) -> None:
    """Resume runs waiting on this event (contract §13). Arrives with M1-13; a no-op until then."""
