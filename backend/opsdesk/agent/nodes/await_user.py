"""Wait nodes: the only nodes that interrupt.

LangGraph re-runs an interrupted node from its start on resume, so these nodes do nothing before
`interrupt`; the question or consent prompt is sent once by the node before them.
"""

from __future__ import annotations

from opsdesk.agent import consent as consent_mgr
from opsdesk.agent import persistence
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.nodes import NodeHooks, resolve_context
from opsdesk.agent.schemas import AgentMessage
from opsdesk.agent.standins import standin_store
from opsdesk.core.time import now


async def clarify(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    candidates = state.candidates_by_issue.get(state.clarify_issue_id or "", [])
    payload = hooks.interrupt(
        {
            "kind": "clarify",
            "run_id": state.run_id,
            "issue_id": state.clarify_issue_id,
            "candidates": [b.ref for b in candidates],
        }
    )
    state.started_at = now()
    answer = str(payload.get("answer", "")) if isinstance(payload, dict) else str(payload)
    return await resolve_context.apply_answer(state, answer, hooks)


async def consent(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    pending = [c for c in state.consent_requests if c.state == "pending"]
    cr = pending[-1] if pending else state.consent_requests[-1]
    payload = hooks.interrupt(
        {
            "kind": "consent",
            "run_id": state.run_id,
            "consent_request_id": cr.id,
            "operation_id": cr.operation_id,
            "quote_hash": cr.quote_hash,
        }
    )
    state.started_at = now()
    principal = state.principal.to_principal()

    # A chat message arrived while waiting for consent: attempt deterministic NL parsing.
    if isinstance(payload, dict) and payload.get("kind") == "user_message":
        user_text = str(payload.get("text", ""))
        msg_id = payload.get("message_id")
        if isinstance(msg_id, str) and not any(m.id == msg_id for m in state.messages):
            state.messages.append(
                AgentMessage(
                    id=msg_id,
                    session_id=state.session_id,
                    role="user",
                    content=user_text,
                    created_at=now(),
                    run_id=state.run_id,
                )
            )
        last_assistant = next((m.content for m in reversed(state.messages) if m.role == "assistant"), None)
        nl_decision = consent_mgr.natural_language_decision(
            user_text,
            pending,
            last_assistant_message=last_assistant,
        )
        if nl_decision is None:
            state.consent_remind_count += 1
            state.route = "remind"
            return state

        target = pending[0]
        op = standin_store().operations.get(target.operation_id)
        if op is None:
            op = next((o for o in reversed(state.operations) if o.id == target.operation_id), None)
        outcome = consent_mgr.validate_decision(
            target,
            nl_decision,
            target.quote_hash,
            at=now(),
            quote_valid_until=op.quote.valid_until if op is not None else None,
        )
        await persistence.upsert_consent_request(principal, outcome.request)
        state.consent_requests = [outcome.request if c.id == target.id else c for c in state.consent_requests]
        state.consent_decision = {
            "decision": nl_decision,
            "consent_request_id": target.id,
            "quote_hash": target.quote_hash,
            "expired": outcome.expired,
        }
        await persistence.resolve_wait(principal, target.id)
        await persistence.update_session_status(principal, state.session_id, "active")
        state.route = "continue"
        return state

    if isinstance(payload, dict):
        state.consent_decision = dict(payload)
    else:
        state.consent_decision = {"decision": str(payload), "consent_request_id": cr.id, "quote_hash": cr.quote_hash}
    await persistence.resolve_wait(principal, cr.id)
    await persistence.update_session_status(principal, state.session_id, "active")
    state.route = "continue"
    return state
