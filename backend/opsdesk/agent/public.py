"""Facade other modules may import (contract §11.1, §12)."""

from opsdesk.agent import persistence
from opsdesk.agent.runtime import get_runtime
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
from opsdesk.core import events, tenancy
from opsdesk.core.events import EventEnvelope
from opsdesk.core.tenancy import Principal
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
    "register_event_subscriptions",
    "resume_on_event",
]

_PUBLIC_READ_PRINCIPAL = Principal(role="ops_agent", display_name="OpsDesk")

SUBSCRIBED_EVENTS: tuple[str, ...] = (
    "supply.waiver.decided",
    "supply.side_message.added",
    "transactions.approval.decided",
    "travel.refund.status_changed",
)


async def get_brief(ticket_id: str) -> HandoffBrief | None:
    """The latest hand-off brief for a ticket from the agent DB tables, or None."""
    ctx = tenancy.current_or_none()
    principal = ctx.principal if ctx is not None else _PUBLIC_READ_PRINCIPAL
    return await persistence.get_brief_for_ticket(principal, ticket_id)


async def resume_on_event(event: EventEnvelope) -> None:
    """Resume runs waiting on this event (contract §13)."""
    await get_runtime().resume_on_event(event)


def register_event_subscriptions() -> None:
    """Subscribe the agent runtime to the four external-event topics from contract §10.2."""
    for topic in SUBSCRIBED_EVENTS:
        events.subscribe(topic, resume_on_event)


register_event_subscriptions()
