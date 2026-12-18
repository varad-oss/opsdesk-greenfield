"""Resolve-context stage: resolve bookings per issue, asking at most one clarifying question."""

from __future__ import annotations

import re
from collections.abc import Mapping

from opsdesk.agent import nlu, persistence, registry
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.events import (
    AssistantMessageEvent,
    RunWaitingData,
    RunWaitingEvent,
    StageChangedData,
    StageChangedEvent,
    StepCompletedEvent,
)
from opsdesk.agent.nodes import NodeHooks, deterministic_id
from opsdesk.agent.schemas import AgentMessage, CaseIssue
from opsdesk.agent.standins import BookingSnapshot, SearchBookingsOutput, tools_for_runtime
from opsdesk.core.tenancy import Principal
from opsdesk.core.time import now
from opsdesk.core.tools import ToolSpec

_REF_RE = re.compile(r"\bTBOH-\d{6}\b")


def _match_candidate_from_answer(answer: str, candidates: list[BookingSnapshot]) -> BookingSnapshot | None:
    refs = _REF_RE.findall(answer)
    for ref in refs:
        for b in candidates:
            if b.ref == ref:
                return b
    low = answer.lower()
    matched = [
        b
        for b in candidates
        if b.ref.lower() in low
        or b.hotel.lower() in low
        or b.city.lower() in low
        or any(t.lower() in low for t in b.travellers)
        or any(part.lower() in low for t in b.travellers for part in t.split() if len(part) >= 3)
    ]
    if len(matched) == 1:
        return matched[0]
    digits = re.findall(r"\b(\d+)\b", answer)
    if len(digits) == 1:
        idx = int(digits[0]) - 1
        if 0 <= idx < len(candidates):
            return candidates[idx]
    return None


async def _search_bookings_for_params(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    principal: Principal,
    tools: Mapping[str, ToolSpec],
    params: dict[str, str],
    step_suffix: str,
) -> list[BookingSnapshot]:
    call = await registry.execute(
        "travel.search_bookings",
        params,
        principal=principal,
        stage="resolve_context",
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "resolve_context", step_suffix),
        session_id=state.session_id,
        tools=tools,
    )
    state.steps.append(call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=call.step))
    if call.result.ok and isinstance(call.result.data, SearchBookingsOutput):
        return list(call.result.data.bookings)
    return []


async def _resolve_single_issue(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    principal: Principal,
    tools: Mapping[str, ToolSpec],
    issue: CaseIssue,
) -> str:
    """Resolve one issue's booking. Returns 'resolved' | 'ambiguous' | 'missing' | 'not_found'."""
    refs = list(issue.entities.booking_refs)
    if refs:
        ref = refs[0]
        call = await registry.execute(
            "travel.get_booking",
            {"booking_ref": ref},
            principal=principal,
            stage="resolve_context",
            run_id=state.run_id,
            step_id=deterministic_id("stp", state.run_id, "resolve_context", f"get_{issue.ordinal}_{ref}"),
            session_id=state.session_id,
            tools=tools,
        )
        state.steps.append(call.step)
        state.step_counter += 1
        await persistence.upsert_step(principal, call.step)
        hooks.emit(state.session_id, StepCompletedEvent(data=call.step))

        if call.result.ok and isinstance(call.result.data, BookingSnapshot):
            booking = call.result.data
            state.bookings[booking.ref] = booking
            state.booking_ref_by_issue[issue.id] = booking.ref
            return "resolved"

        state.handoff_reasons_by_issue[issue.id] = f"Booking {ref} was not found for your agency."
        return "not_found"

    names = list(issue.entities.traveller_names)
    cities = list(state.cities_by_issue.get(issue.id, []))
    if not names and not cities:
        return "missing"

    by_name: dict[str, BookingSnapshot] = {}
    for idx, name in enumerate(names[:3]):
        for b in await _search_bookings_for_params(
            state,
            hooks,
            principal=principal,
            tools=tools,
            params={"traveller_name": name},
            step_suffix=f"name_{issue.ordinal}_{idx}_{name.lower()}",
        ):
            by_name[b.ref] = b

    by_city: dict[str, BookingSnapshot] = {}
    for idx, city in enumerate(cities[:3]):
        for b in await _search_bookings_for_params(
            state,
            hooks,
            principal=principal,
            tools=tools,
            params={"city": city},
            step_suffix=f"city_{issue.ordinal}_{idx}_{city.lower()}",
        ):
            by_city[b.ref] = b

    if names and cities:
        common_refs = [r for r in by_name if r in by_city]
        if common_refs:
            matches = [by_name[r] for r in common_refs]
        elif by_name:
            matches = list(by_name.values())
        else:
            matches = list(by_city.values())
    elif names:
        matches = list(by_name.values())
    else:
        matches = list(by_city.values())

    if len(matches) == 0:
        state.handoff_reasons_by_issue[issue.id] = "No matching booking was found for your agency."
        return "not_found"

    if len(matches) == 1:
        booking = matches[0]
        state.bookings[booking.ref] = booking
        state.booking_ref_by_issue[issue.id] = booking.ref
        if booking.ref not in issue.entities.booking_refs:
            issue.entities.booking_refs.append(booking.ref)
            await persistence.upsert_issue(principal, issue)
        return "resolved"

    state.candidates_by_issue[issue.id] = matches
    return "ambiguous"


async def _select_actionable_and_route(state: CaseFile, principal: Principal) -> CaseFile:
    """Pick the first resolved cancellation issue to execute; mark all others for handoff."""
    # shortcut: one cancellation per run; later cancellation issues are handed off until M1-09 sequences them
    actionable: CaseIssue | None = None
    for issue in state.issues:
        if issue.explicit_request == "cancel_booking" and issue.id in state.booking_ref_by_issue:
            actionable = issue
            break

    if actionable is not None:
        state.actionable_issue_id = actionable.id
        actionable.status = "investigating"
        await persistence.upsert_issue(principal, actionable)
        for other in state.issues:
            if other.id == actionable.id:
                continue
            if other.id not in state.handoff_reasons_by_issue:
                if other.explicit_request == "cancel_booking" and other.id in state.booking_ref_by_issue:
                    state.handoff_reasons_by_issue[other.id] = (
                        "Additional cancellation request queued for follow-up by an operations specialist."
                    )
                else:
                    label = other.intent_code.replace("_", " ")
                    state.handoff_reasons_by_issue[other.id] = (
                        f"Request ({label}) requires follow-up by an operations specialist."
                    )
        state.route = "continue"
        return state

    state.actionable_issue_id = None
    if len(state.issues) == 1:
        only = state.issues[0]
        state.handoff_reason = state.handoff_reasons_by_issue.get(only.id) or (
            f"Request intent '{only.intent_code}' is outside the automated cancellation flow."
        )
    else:
        state.handoff_reason = "None of the identified requests can be executed automatically."
    state.route = "handoff"
    return state


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    principal = state.principal.to_principal()
    state.stage = "resolve_context"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="resolve_context")))

    tools = tools_for_runtime()
    ambiguous_issues: list[CaseIssue] = []
    missing_issues: list[CaseIssue] = []

    for issue in state.issues:
        outcome = await _resolve_single_issue(state, hooks, principal=principal, tools=tools, issue=issue)
        if outcome == "ambiguous":
            ambiguous_issues.append(issue)
        elif outcome == "missing":
            missing_issues.append(issue)

    # At most one clarifying question per run; ask about the first ambiguous/missing issue and hand off the rest.
    needs_clarify = [*ambiguous_issues, *missing_issues]
    if needs_clarify:
        target = needs_clarify[0]
        for extra in needs_clarify[1:]:
            state.handoff_reasons_by_issue[extra.id] = (
                "Additional booking details are needed; handed off to an operations specialist."
            )

        state.clarify_issue_id = target.id
        candidates = state.candidates_by_issue.get(target.id, [])
        if candidates:
            state.clarify_mode = "disambiguate"
            options_text = "; ".join(
                f"{i + 1}) {b.ref} — {b.hotel}, {b.city} ({', '.join(b.travellers)})" for i, b in enumerate(candidates)
            )
            question = f"I found multiple matching bookings: {options_text}. Which booking did you mean?"
            target.ambiguities = [b.ref for b in candidates]
        else:
            state.clarify_mode = "missing"
            question = (
                "Which booking would you like me to help with? Please share the booking reference, "
                "traveller name, or hotel and city."
            )
            if "booking_ref" not in target.missing:
                target.missing.append("booking_ref")

        if not state.clarify_prompted:
            msg = AgentMessage(
                id=deterministic_id("amsg", state.run_id, "clarify"),
                session_id=state.session_id,
                role="assistant",
                content=question,
                created_at=now(),
                run_id=state.run_id,
            )
            state.messages.append(msg)
            state.open_questions = [question]
            state.clarify_prompted = True
            target.status = "awaiting_user"
            await persistence.upsert_issue(principal, target)
            await persistence.add_message(principal, msg)
            await persistence.update_session_status(principal, state.session_id, "waiting_user")
            await persistence.register_wait(principal, state.run_id, "user", f"clarify:{state.run_id}")
            hooks.emit(state.session_id, AssistantMessageEvent(data=msg))
            hooks.emit(
                state.session_id,
                RunWaitingEvent(
                    data=RunWaitingData(
                        run_id=state.run_id,
                        waiting_for="user",
                        detail="Waiting for booking clarification",
                    )
                ),
            )

        state.route = "ask"
        return state

    return await _select_actionable_and_route(state, principal)


async def apply_answer(state: CaseFile, answer: str, hooks: NodeHooks) -> CaseFile:
    """Resolve the clarifying question with the user's reply (runs in await_clarify after interrupt)."""
    principal = state.principal.to_principal()
    issue = state.get_issue(state.clarify_issue_id) or (state.issues[0] if state.issues else None)
    state.clarify_answer = answer
    await persistence.resolve_wait(principal, f"clarify:{state.run_id}")
    await persistence.update_session_status(principal, state.session_id, "active")

    if issue is None:
        state.route = "handoff"
        state.handoff_reason = "No open issue found for clarification."
        return state

    if state.clarify_mode == "disambiguate":
        candidates = state.candidates_by_issue.get(issue.id, [])
        chosen = _match_candidate_from_answer(answer, candidates)
        if chosen is None:
            state.handoff_reasons_by_issue[issue.id] = (
                "Could not unambiguously match your reply to one of the candidate bookings."
            )
        else:
            state.bookings[chosen.ref] = chosen
            state.booking_ref_by_issue[issue.id] = chosen.ref
            state.open_questions = []
            issue.entities.booking_refs = [chosen.ref]
            issue.ambiguities = []
            issue.status = "investigating"
            await persistence.upsert_issue(principal, issue)
    else:
        # Missing booking details: extract ref / names / cities from the user's reply and resolve once.
        refs = nlu.extract_booking_refs(answer)
        if refs:
            issue.entities.booking_refs = [refs[0]]
        else:
            names = nlu.extract_traveller_names(answer)
            cities = nlu.extract_cities(answer)
            if names:
                issue.entities.traveller_names = names
            if cities:
                state.cities_by_issue[issue.id] = cities

        tools = tools_for_runtime()
        outcome = await _resolve_single_issue(state, hooks, principal=principal, tools=tools, issue=issue)
        state.open_questions = []
        if outcome != "resolved" and issue.id not in state.handoff_reasons_by_issue:
            state.handoff_reasons_by_issue[issue.id] = "Could not identify a single matching booking from your reply."

    return await _select_actionable_and_route(state, principal)
