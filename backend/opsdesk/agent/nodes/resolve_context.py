"""Resolve-context stage: look up booking by ref or search, disambiguating with one question."""

from __future__ import annotations

import re

from opsdesk.agent import persistence, registry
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
from opsdesk.agent.schemas import AgentMessage
from opsdesk.agent.standins import BookingSnapshot, SearchBookingsOutput, tools_for_runtime
from opsdesk.core.time import now

_STOPWORDS = frozenset(
    {
        "please",
        "cancel",
        "cancellation",
        "booking",
        "hotel",
        "stay",
        "the",
        "for",
        "and",
        "with",
        "from",
        "this",
        "that",
        "their",
        "our",
        "mr",
        "mrs",
        "ms",
        "dr",
        "family",
        "flight",
        "cancelled",
        "canceled",
        "without",
        "charges",
        "charge",
        "now",
        "need",
        "want",
        "would",
        "like",
        "can",
        "you",
        "help",
        "check",
        "refund",
        "airspace",
        "closure",
    }
)
_WORD_RE = re.compile(r"[A-Za-z]{3,}")
_REF_RE = re.compile(r"\bTBOH-\d{6}\b")


def _extract_search_terms(text: str) -> list[str]:
    terms: list[str] = []
    for raw in _WORD_RE.findall(text):
        low = raw.lower()
        if low in _STOPWORDS:
            continue
        # Handle plural family names like "Raos" -> "Rao"
        cleaned = raw[:-1] if low.endswith("s") and len(raw) >= 4 else raw
        if cleaned.lower() not in [t.lower() for t in terms]:
            terms.append(cleaned)
    return terms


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
    ]
    if len(matched) == 1:
        return matched[0]
    # Support numeric choice like "1" or "2"
    digits = re.findall(r"\b(\d+)\b", answer)
    if len(digits) == 1:
        idx = int(digits[0]) - 1
        if 0 <= idx < len(candidates):
            return candidates[idx]
    return None


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    principal = state.principal.to_principal()
    state.stage = "resolve_context"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="resolve_context")))

    tools = tools_for_runtime()
    issue = state.issues[0] if state.issues else None
    refs = list(issue.entities.booking_refs) if issue is not None else []

    if refs:
        ref = refs[0]
        call = await registry.execute(
            "travel.get_booking",
            {"booking_ref": ref},
            principal=principal,
            stage="resolve_context",
            run_id=state.run_id,
            step_id=deterministic_id("stp", state.run_id, "resolve_context", ref),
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
            state.target_booking_ref = booking.ref
            state.route = "continue"
            return state

        state.route = "handoff"
        state.handoff_reason = f"Booking {ref} was not found for your agency."
        return state

    # No explicit booking ref: search using names / city extracted from the user message.
    user_messages = [m for m in state.messages if m.role == "user"]
    latest_text = user_messages[-1].content if user_messages else ""
    terms = _extract_search_terms(latest_text)

    found_by_ref: dict[str, BookingSnapshot] = {}
    for idx, term in enumerate(terms[:5]):
        call = await registry.execute(
            "travel.search_bookings",
            {"query": term},
            principal=principal,
            stage="resolve_context",
            run_id=state.run_id,
            step_id=deterministic_id("stp", state.run_id, "resolve_context", f"search_{idx}_{term.lower()}"),
            session_id=state.session_id,
            tools=tools,
        )
        state.steps.append(call.step)
        state.step_counter += 1
        await persistence.upsert_step(principal, call.step)
        hooks.emit(state.session_id, StepCompletedEvent(data=call.step))

        if call.result.ok and isinstance(call.result.data, SearchBookingsOutput):
            for b in call.result.data.bookings:
                found_by_ref[b.ref] = b
            if len(found_by_ref) > 0:
                break

    candidates = list(found_by_ref.values())
    if len(candidates) == 0:
        state.route = "handoff"
        state.handoff_reason = "No matching booking was found for your agency."
        return state

    if len(candidates) == 1:
        booking = candidates[0]
        state.bookings[booking.ref] = booking
        state.target_booking_ref = booking.ref
        if issue is not None and booking.ref not in issue.entities.booking_refs:
            issue.entities.booking_refs.append(booking.ref)
            await persistence.upsert_issue(principal, issue)
        state.route = "continue"
        return state

    # Multiple matches: ask exactly one clarifying question and interrupt for the answer.
    state.candidate_bookings = candidates
    options_text = "; ".join(
        f"{i + 1}) {b.ref} — {b.hotel}, {b.city} ({', '.join(b.travellers)})" for i, b in enumerate(candidates)
    )
    question = f"I found multiple matching bookings: {options_text}. Which booking would you like to cancel?"

    if not state.clarify_prompted:  # a fresh message on the same thread may re-enter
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
        if issue is not None:
            issue.status = "awaiting_user"
            issue.ambiguities = [b.ref for b in candidates]
            await persistence.upsert_issue(principal, issue)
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
                    detail="Waiting for booking disambiguation",
                )
            ),
        )

    state.route = "ask"
    return state


async def apply_answer(state: CaseFile, answer: str) -> CaseFile:
    """Resolve the clarifying question with the user's reply (runs in the await_clarify node)."""
    principal = state.principal.to_principal()
    issue = state.issues[0] if state.issues else None
    state.clarify_answer = answer
    await persistence.resolve_wait(principal, f"clarify:{state.run_id}")
    await persistence.update_session_status(principal, state.session_id, "active")

    chosen = _match_candidate_from_answer(answer, state.candidate_bookings)
    if chosen is None:
        state.route = "handoff"
        state.handoff_reason = "Could not unambiguously match your reply to one of the candidate bookings."
        return state

    state.bookings[chosen.ref] = chosen
    state.target_booking_ref = chosen.ref
    state.open_questions = []
    if issue is not None:
        issue.entities.booking_refs = [chosen.ref]
        issue.ambiguities = []
        issue.status = "investigating"
        await persistence.upsert_issue(principal, issue)
    state.route = "continue"
    return state
