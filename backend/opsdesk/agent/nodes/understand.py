"""Understand stage: structured NLU parsing, deterministic reconciliation, and CaseIssue creation."""

from __future__ import annotations

import time

from opsdesk.agent import handoff_composer, nlu, persistence
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.events import IssueIdentifiedEvent, StageChangedData, StageChangedEvent, StepCompletedEvent
from opsdesk.agent.nodes import NodeHooks, deterministic_id
from opsdesk.agent.schemas import AgentStep, CaseIssue
from opsdesk.ai.public import suggest_intents
from opsdesk.core.errors import ProblemError
from opsdesk.core.time import now

_HANDLED_FAILURE_CODES = frozenset({"upstream_unavailable", "upstream_rejected", "budget_exceeded"})


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    started = time.perf_counter()
    principal = state.principal.to_principal()
    state.stage = "understand"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="understand")))

    if await handoff_composer.check_wall_clock(state, hooks, stage="understand"):
        return state

    user_messages = [m for m in state.messages if m.role == "user"]
    latest_text = user_messages[-1].content if user_messages else ""
    step_id = deterministic_id("stp", state.run_id, "understand", "0")

    try:
        parsed = await nlu.parse(
            latest_text,
            run_id=state.run_id,
            step_id=step_id,
            agency_id=principal.agency_id,
        )
    except ProblemError as exc:
        if exc.code not in _HANDLED_FAILURE_CODES:
            raise
        step = AgentStep(
            id=step_id,
            run_id=state.run_id,
            stage="understand",
            kind="llm",
            name="nlu.parse",
            summary=f"NLU failed ({exc.code}): {exc.detail}",
            status="error",
            latency_ms=round((time.perf_counter() - started) * 1000),
            at=now(),
        )
        state.steps.append(step)
        state.step_counter += 1
        await persistence.upsert_step(principal, step)
        hooks.emit(state.session_id, StepCompletedEvent(data=step))

        state.issues = []
        if exc.code == "budget_exceeded":
            await handoff_composer.trigger_budget_handoff(
                state,
                hooks,
                stage="understand",
                detail="Run budget limit exceeded during request parsing; handing off to an operations specialist.",
            )
            return state
        state.route = "handoff"
        state.handoff_reason = (
            "I could not parse your request automatically right now due to a temporary service issue."
        )
        return state
    except TimeoutError:
        step = AgentStep(
            id=step_id,
            run_id=state.run_id,
            stage="understand",
            kind="llm",
            name="nlu.parse",
            summary="NLU timed out",
            status="error",
            latency_ms=round((time.perf_counter() - started) * 1000),
            at=now(),
        )
        state.steps.append(step)
        state.step_counter += 1
        await persistence.upsert_step(principal, step)
        hooks.emit(state.session_id, StepCompletedEvent(data=step))

        state.issues = []
        state.route = "handoff"
        state.handoff_reason = "I could not parse your request in time due to a temporary service timeout."
        return state

    issues: list[CaseIssue] = []
    cities_by_issue: dict[str, list[str]] = {}
    for idx, item in enumerate(parsed.issues, start=1):
        issue_id = deterministic_id("iss", state.run_id, str(idx))
        issue = CaseIssue(
            id=issue_id,
            session_id=state.session_id,
            ordinal=idx,
            summary=item.summary,
            intent_code=item.intent_code,
            explicit_request=item.explicit_request,
            entities=item.entities,
            missing=list(item.missing),
            ambiguities=list(item.ambiguities),
            status="open",
        )
        issues.append(issue)
        if item.cities:
            cities_by_issue[issue_id] = list(item.cities)
        await persistence.upsert_issue(principal, issue)
        hooks.emit(state.session_id, IssueIdentifiedEvent(data=issue))

    state.issues = issues
    state.cities_by_issue = cities_by_issue

    # Optional cross-check via suggest_intents; model's intent always wins.
    cross_check = ""
    if len(issues) == 1:
        suggestions = await suggest_intents(latest_text, limit=1)
        if suggestions and suggestions[0].code != issues[0].intent_code:
            cross_check = f"; suggest_intents={suggestions[0].code}"

    reconcile_note = f"; reconciled: {', '.join(parsed.notes)}" if parsed.notes else ""
    summary_items = ", ".join(f"{i.ordinal}:{i.intent_code}/{i.explicit_request or '-'}" for i in issues) or "none"

    step = AgentStep(
        id=step_id,
        run_id=state.run_id,
        stage="understand",
        kind="llm",
        name="nlu.parse",
        summary=f"Parsed {len(issues)} issue(s) [{summary_items}]{cross_check}{reconcile_note}",
        status="ok",
        latency_ms=round((time.perf_counter() - started) * 1000),
        at=now(),
    )
    state.steps.append(step)
    state.step_counter += 1
    await persistence.upsert_step(principal, step)
    hooks.emit(state.session_id, StepCompletedEvent(data=step))

    if state.budget.exceeded:
        await handoff_composer.trigger_budget_handoff(state, hooks, stage="understand")
    elif not issues:
        state.route = "handoff"
        state.handoff_reason = "I could not identify an actionable booking request in your message."
    else:
        state.route = "continue"

    return state
