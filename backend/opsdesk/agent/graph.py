"""Graph topology and pure routing functions for the orchestrator (zero LangGraph imports)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Literal

from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.nodes import (
    NodeHooks,
    analyse_documents,
    await_user,
    converse,
    execute,
    handoff,
    investigate,
    plan,
    reason,
    resolve_context,
    understand,
    verify,
)

NodeName = Literal[
    "understand",
    "resolve_context",
    "plan",
    "investigate",
    "analyse_documents",
    "reason",
    "converse",
    "consent_remind",
    "await_clarify",
    "await_consent",
    "await_external",
    "execute",
    "verify",
    "handoff",
]
NodeFn = Callable[[CaseFile, NodeHooks], Awaitable[CaseFile]]

ENTRY_NODE: NodeName = "understand"

NODES: dict[NodeName, NodeFn] = {
    "understand": understand.run,
    "resolve_context": resolve_context.run,
    "plan": plan.run,
    "investigate": investigate.run,
    "analyse_documents": analyse_documents.run,
    "reason": reason.run,
    "converse": converse.run,
    "consent_remind": converse.remind_consent,
    "await_clarify": await_user.clarify,
    "await_consent": await_user.consent,
    "await_external": await_user.external,
    "execute": execute.run,
    "verify": verify.run,
    "handoff": handoff.run,
}


def route_after_understand(state: CaseFile) -> Literal["resolve_context", "handoff"]:
    return "resolve_context" if state.route == "continue" else "handoff"


def route_after_resolve_context(state: CaseFile) -> Literal["plan", "await_clarify", "handoff"]:
    if state.route == "ask":
        return "await_clarify"
    return "plan" if state.route == "continue" else "handoff"


def route_after_clarify(state: CaseFile) -> Literal["plan", "handoff"]:
    return "plan" if state.route == "continue" else "handoff"


def route_after_plan(state: CaseFile) -> Literal["investigate", "handoff"]:
    return "investigate" if state.route == "continue" else "handoff"


def route_after_investigate(state: CaseFile) -> Literal["analyse_documents", "handoff"]:
    return "analyse_documents" if state.route == "continue" else "handoff"


def route_after_analyse_documents(state: CaseFile) -> Literal["reason", "handoff"]:
    return "reason" if state.route == "continue" else "handoff"


def route_after_reason(state: CaseFile) -> Literal["converse", "handoff"]:
    return "converse" if state.route == "continue" else "handoff"


def route_after_converse(state: CaseFile) -> Literal["await_consent", "execute", "handoff", "end"]:
    if state.route == "execute":
        return "execute"
    if state.route == "continue":
        return "await_consent"
    if state.route == "done":
        return "end"
    return "handoff"


def route_after_await_consent(state: CaseFile) -> Literal["execute", "consent_remind"]:
    if state.route == "remind":
        return "consent_remind"
    return "execute"


def route_after_consent_remind(state: CaseFile) -> Literal["await_consent", "handoff"]:
    return "await_consent" if state.route == "continue" else "handoff"


def route_after_execute(state: CaseFile) -> Literal["verify", "reason", "await_external", "handoff", "end"]:
    if state.route == "wait_external":
        return "await_external"
    if state.route == "requote":
        return "reason"
    if state.route == "continue":
        return "verify"
    if state.route == "done":
        return "end"
    return "handoff"


def route_after_await_external(state: CaseFile) -> Literal["reason", "execute", "verify", "handoff", "end"]:
    if state.route == "requote":
        return "reason"
    if state.route == "execute":
        return "execute"
    if state.route == "verify":
        return "verify"
    if state.route == "done":
        return "end"
    return "handoff"


def route_after_verify(state: CaseFile) -> Literal["handoff", "end"]:
    return "end" if state.route == "done" else "handoff"
