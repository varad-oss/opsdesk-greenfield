"""Graph topology and pure routing functions for the thin-slice orchestrator (zero LangGraph imports)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Literal

from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.nodes import (
    NodeHooks,
    await_user,
    converse,
    execute,
    handoff,
    investigate,
    reason,
    resolve_context,
    understand,
    verify,
)

NodeName = Literal[
    "understand",
    "resolve_context",
    "investigate",
    "reason",
    "converse",
    "await_clarify",
    "await_consent",
    "execute",
    "verify",
    "handoff",
]
NodeFn = Callable[[CaseFile, NodeHooks], Awaitable[CaseFile]]

ENTRY_NODE: NodeName = "understand"

NODES: dict[NodeName, NodeFn] = {
    "understand": understand.run,
    "resolve_context": resolve_context.run,
    "investigate": investigate.run,
    "reason": reason.run,
    "converse": converse.run,
    "await_clarify": await_user.clarify,
    "await_consent": await_user.consent,
    "execute": execute.run,
    "verify": verify.run,
    "handoff": handoff.run,
}


def route_after_understand(state: CaseFile) -> Literal["resolve_context", "handoff"]:
    return "resolve_context" if state.route == "continue" else "handoff"


def route_after_resolve_context(state: CaseFile) -> Literal["investigate", "await_clarify", "handoff"]:
    if state.route == "ask":
        return "await_clarify"
    return "investigate" if state.route == "continue" else "handoff"


def route_after_clarify(state: CaseFile) -> Literal["investigate", "handoff"]:
    return "investigate" if state.route == "continue" else "handoff"


def route_after_converse(state: CaseFile) -> Literal["await_consent", "handoff"]:
    return "await_consent" if state.route == "continue" else "handoff"


def route_after_investigate(state: CaseFile) -> Literal["reason", "handoff"]:
    return "reason" if state.route == "continue" else "handoff"


def route_after_reason(state: CaseFile) -> Literal["converse", "handoff"]:
    return "converse" if state.route == "continue" else "handoff"


def route_after_execute(state: CaseFile) -> Literal["verify", "handoff", "end"]:
    if state.route == "continue":
        return "verify"
    if state.route == "done":
        return "end"
    return "handoff"


def route_after_verify(state: CaseFile) -> Literal["handoff", "end"]:
    return "end" if state.route == "done" else "handoff"
