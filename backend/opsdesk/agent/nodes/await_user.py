"""Wait nodes: the only nodes that interrupt.

LangGraph re-runs an interrupted node from its start on resume, so these nodes do nothing before
`interrupt`; the question or consent prompt is sent once by the node before them.
"""

from __future__ import annotations

from opsdesk.agent import persistence
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.nodes import NodeHooks, resolve_context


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
    answer = str(payload.get("answer", "")) if isinstance(payload, dict) else str(payload)
    return await resolve_context.apply_answer(state, answer, hooks)


async def consent(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    cr = state.consent_requests[-1]
    payload = hooks.interrupt(
        {
            "kind": "consent",
            "run_id": state.run_id,
            "consent_request_id": cr.id,
            "operation_id": cr.operation_id,
            "quote_hash": cr.quote_hash,
        }
    )
    if isinstance(payload, dict):
        state.consent_decision = dict(payload)
    else:
        state.consent_decision = {"decision": str(payload), "consent_request_id": cr.id, "quote_hash": cr.quote_hash}
    principal = state.principal.to_principal()
    await persistence.resolve_wait(principal, cr.id)
    await persistence.update_session_status(principal, state.session_id, "active")
    state.route = "continue"
    return state
