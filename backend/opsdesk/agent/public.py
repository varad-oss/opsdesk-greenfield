"""Facade other modules may import (contract §11.1, §12)."""

from typing import Any, Literal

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
from opsdesk.core.errors import ProblemError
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
    "record_consent_proof",
    "register_event_subscriptions",
    "resolve_consent",
    "resume_on_event",
]

_PUBLIC_READ_PRINCIPAL = Principal(role="ops_agent", display_name="OpsDesk")

SUBSCRIBED_EVENTS: tuple[str, ...] = (
    "supply.waiver.decided",
    "supply.side_message.added",
    "transactions.approval.decided",
    "transactions.operation.state_changed",
    "travel.refund.status_changed",
)

# Bounded in-memory cache of authenticated consent metadata (channel, selected conditions, evidence message)
# recorded when a user decides on a ConsentRequest via POST /consent or explicit NL confirmation.
_MAX_CONSENT_PROOFS = 1024
_CONSENT_PROOFS: dict[str, dict[str, Any]] = {}


def record_consent_proof(
    consent_request_id: str,
    *,
    conditions: list[dict[str, Any]] | None = None,
    channel: Literal["assistant_card", "assistant_message", "ops_console"] = "assistant_card",
    evidence_message_id: str | None = None,
    only_if_missing: bool = False,
) -> None:
    """Store authenticated consent channel/conditions for `transactions.record_consent` resolution."""
    if only_if_missing and consent_request_id in _CONSENT_PROOFS:
        return
    if len(_CONSENT_PROOFS) >= _MAX_CONSENT_PROOFS and consent_request_id not in _CONSENT_PROOFS:
        _CONSENT_PROOFS.pop(next(iter(_CONSENT_PROOFS)))
    _CONSENT_PROOFS[consent_request_id] = {
        "conditions": [dict(c) for c in (conditions or [])],
        "channel": channel,
        "evidence_message_id": evidence_message_id,
    }


async def resolve_consent(
    ctx: ToolContext,
    *,
    operation_id: str,
    consent_request_id: str,
    quote_hash: str,
    decision: Literal["approved", "declined"],
) -> dict[str, Any]:
    """Authenticate a persisted ConsentRequestRow for `transactions.tools.ledger_tools`."""
    if not ctx.session_id:
        raise ProblemError("consent_required", detail="Consent requires an active assistant session.")
    request = await persistence.get_consent_request(ctx.principal, ctx.session_id, consent_request_id)
    if request is None:
        raise ProblemError("consent_mismatch", detail="Consent request was not found for this session.")
    if request.operation_id != operation_id or request.quote_hash != quote_hash or request.state != decision:
        raise ProblemError("consent_mismatch", detail="Consent request does not match the operation decision.")

    proof = _CONSENT_PROOFS.get(consent_request_id, {})
    offered_types = {c.type for c in request.conditions_offered}
    selected_conditions = [
        c for c in proof.get("conditions", []) if isinstance(c, dict) and c.get("type") in offered_types
    ]
    return {
        "quote_hash": request.quote_hash,
        "decision": request.state,
        "conditions": selected_conditions,
        "channel": proof.get("channel", "assistant_card"),
        "evidence_message_id": proof.get("evidence_message_id"),
    }


async def get_brief(ticket_id: str) -> HandoffBrief | None:
    """The latest hand-off brief for a ticket from the agent DB tables, or None."""
    ctx = tenancy.current_or_none()
    principal = ctx.principal if ctx is not None else _PUBLIC_READ_PRINCIPAL
    return await persistence.get_brief_for_ticket(principal, ticket_id)


async def resume_on_event(event: EventEnvelope) -> None:
    """Resume runs waiting on this event (contract §13)."""
    await get_runtime().resume_on_event(event)


def register_event_subscriptions() -> None:
    """Subscribe the agent runtime to the external-event topics from contract §10.2."""
    for topic in SUBSCRIBED_EVENTS:
        events.subscribe(topic, resume_on_event)


register_event_subscriptions()
