"""Understand stage: deterministic intent, booking ref extraction, and single CaseIssue."""

from __future__ import annotations

import re
import time

from opsdesk.agent import persistence
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.events import IssueIdentifiedEvent, StageChangedData, StageChangedEvent, StepCompletedEvent
from opsdesk.agent.nodes import NodeHooks, deterministic_id
from opsdesk.agent.schemas import AgentStep, CaseIssue, IssueEntities
from opsdesk.ai.public import suggest_intents
from opsdesk.core.time import now

_BOOKING_REF_RE = re.compile(r"\bTBOH-\d{6}\b")
_CANCEL_CUES = ("cancel", "cancellation", "call off", "drop the booking")
_FLIGHT_ONLY_RE = re.compile(
    r"\b(?:flight|airline)\b[^.?!]{0,40}\b(?:cancelled|canceled)\b",
    re.IGNORECASE,
)


def _is_explicit_cancellation(text: str, top_intent: str) -> bool:
    if top_intent in ("cancellation", "cancellation_waiver"):
        return True
    # Strip mentions of "flight was cancelled" before checking for a booking cancellation request.
    stripped = _FLIGHT_ONLY_RE.sub("", text).lower()
    return any(cue in stripped for cue in _CANCEL_CUES)


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    started = time.perf_counter()
    principal = state.principal.to_principal()
    state.stage = "understand"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="understand")))

    user_messages = [m for m in state.messages if m.role == "user"]
    latest_text = user_messages[-1].content if user_messages else ""

    booking_refs = list(dict.fromkeys(_BOOKING_REF_RE.findall(latest_text)))
    suggestions = await suggest_intents(latest_text, booking_ref=booking_refs[0] if booking_refs else None, limit=3)
    top_intent = suggestions[0].code if suggestions else "other"

    explicit_cancel = _is_explicit_cancellation(latest_text, top_intent)
    intent_code = "cancellation" if explicit_cancel else top_intent
    explicit_request = "cancel_booking" if explicit_cancel else None

    issue_id = deterministic_id("iss", state.run_id, "0")
    issue = CaseIssue(
        id=issue_id,
        session_id=state.session_id,
        ordinal=1,
        summary=latest_text[:160].strip() or "Agency request",
        intent_code=intent_code,
        explicit_request=explicit_request,
        entities=IssueEntities(booking_refs=booking_refs),
        status="investigating" if explicit_cancel else "open",
    )
    state.issues = [issue]

    await persistence.upsert_issue(principal, issue)
    hooks.emit(state.session_id, IssueIdentifiedEvent(data=issue))

    step = AgentStep(
        id=deterministic_id("stp", state.run_id, "understand", "0"),
        run_id=state.run_id,
        stage="understand",
        kind="decision",
        name="understand",
        summary=f"Intent={intent_code}, explicit_request={explicit_request}, refs={booking_refs}",
        status="ok",
        latency_ms=round((time.perf_counter() - started) * 1000),
        at=now(),
    )
    state.steps.append(step)
    state.step_counter += 1
    await persistence.upsert_step(principal, step)
    hooks.emit(state.session_id, StepCompletedEvent(data=step))

    if state.budget.exceeded:
        state.route = "handoff"
        state.handoff_reason = "Run budget limit reached."
    elif not explicit_cancel:
        state.route = "handoff"
        state.handoff_reason = f"Request intent '{intent_code}' is outside the automated cancellation flow."
    else:
        state.route = "continue"

    return state
