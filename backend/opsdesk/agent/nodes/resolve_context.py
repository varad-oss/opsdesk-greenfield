"""Resolve-context stage: resolve bookings per issue and gather prior tickets, SLA, side conversations, and open ops."""

from __future__ import annotations

import re
from collections.abc import Mapping

from opsdesk.agent import adapters, conversation, handoff_composer, nlu, persistence, reasoner, registry
from opsdesk.agent.casefile import CaseFile, IssueContext
from opsdesk.agent.conversation import ReplyPart
from opsdesk.agent.events import (
    IssueIdentifiedEvent,
    RunWaitingData,
    RunWaitingEvent,
    StageChangedData,
    StageChangedEvent,
    StepCompletedEvent,
)
from opsdesk.agent.nodes import NodeHooks, deterministic_id
from opsdesk.agent.playbooks import playbook_for_intent
from opsdesk.agent.reasoner import MISSING_DETAIL, TRANSACTIONAL_REQUESTS
from opsdesk.agent.schemas import CaseIssue
from opsdesk.agent.standins import (
    BookingSnapshot,
    standin_store,
    tools_for_runtime,
    using_standin_tools,
)
from opsdesk.core import tenancy
from opsdesk.core.errors import ProblemError
from opsdesk.core.tenancy import Principal
from opsdesk.core.tools import ToolSpec
from opsdesk.transactions import public as transactions_public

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
    if call.result.ok and call.result.data is not None:
        return adapters.to_bookings_list(call.result.data)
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

        booking = adapters.to_booking_snapshot(call.result.data) if call.result.ok else None
        if booking is not None:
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


async def _gather_issue_context(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    principal: Principal,
    tools: Mapping[str, ToolSpec],
    issue: CaseIssue,
    booking_ref: str,
) -> None:
    """Gather prior tickets, their SLA state, side conversations, and open operations for one resolved issue."""
    ctx_data = IssueContext()

    # 1. Prior tickets for this booking (real M2 cases.find_tickets tool).
    if "cases.find_tickets" in tools:
        tickets_call = await registry.execute(
            "cases.find_tickets",
            {"booking_ref": booking_ref},
            principal=principal,
            stage="resolve_context",
            run_id=state.run_id,
            step_id=deterministic_id("stp", state.run_id, "resolve_context", f"tickets_{issue.ordinal}_{booking_ref}"),
            session_id=state.session_id,
            tools=tools,
        )
        state.steps.append(tickets_call.step)
        state.step_counter += 1
        await persistence.upsert_step(principal, tickets_call.step)
        hooks.emit(state.session_id, StepCompletedEvent(data=tickets_call.step))

        if tickets_call.result.ok and tickets_call.result.data is not None:
            raw_items = getattr(tickets_call.result.data, "items", []) or []
            for idx, t in enumerate(raw_items):
                ticket_id = getattr(t, "id", None)
                entry = {
                    "id": ticket_id,
                    "ticket_number": getattr(t, "ticket_number", None),
                    "title": getattr(t, "title", ""),
                    "status": getattr(t, "status", ""),
                    "intent_code": getattr(t, "intent_code", None),
                }
                # Fetch SLA for up to 5 most recent prior tickets when sla.get_ticket_sla is available.
                if idx < 5 and isinstance(ticket_id, str) and "sla.get_ticket_sla" in tools:
                    sla_call = await registry.execute(
                        "sla.get_ticket_sla",
                        {"ticket_id": ticket_id},
                        principal=principal,
                        stage="resolve_context",
                        run_id=state.run_id,
                        step_id=deterministic_id(
                            "stp", state.run_id, "resolve_context", f"sla_{issue.ordinal}_{ticket_id}"
                        ),
                        session_id=state.session_id,
                        ticket_id=ticket_id,
                        tools=tools,
                    )
                    state.steps.append(sla_call.step)
                    state.step_counter += 1
                    await persistence.upsert_step(principal, sla_call.step)
                    hooks.emit(state.session_id, StepCompletedEvent(data=sla_call.step))
                    if sla_call.result.ok and sla_call.result.data is not None:
                        entry["sla"] = sla_call.result.data.model_dump(mode="json")
                ctx_data.prior_tickets.append(entry)

    # 2. Supplier side conversations for this booking.
    if "supply.list_side_conversations" in tools:
        sc_call = await registry.execute(
            "supply.list_side_conversations",
            {"booking_ref": booking_ref},
            principal=adapters.supply_principal(principal),
            stage="resolve_context",
            run_id=state.run_id,
            step_id=deterministic_id("stp", state.run_id, "resolve_context", f"sc_{issue.ordinal}_{booking_ref}"),
            session_id=state.session_id,
            tools=tools,
        )
        state.steps.append(sc_call.step)
        state.step_counter += 1
        await persistence.upsert_step(principal, sc_call.step)
        hooks.emit(state.session_id, StepCompletedEvent(data=sc_call.step))
        if sc_call.result.ok and sc_call.result.data is not None:
            convs = adapters.to_side_conversations_list(sc_call.result.data)
            if convs is not None:
                ctx_data.side_conversations = convs

    # 3. Open ledger operations on this booking for the principal's agency.
    agency_scope = None if principal.is_staff else principal.agency_id
    open_by_id = {
        op.id: {"id": op.id, "type": op.type, "state": op.state, "booking_ref": op.booking_ref}
        for op in standin_store().open_operations_for_booking(booking_ref, agency_scope)
    }
    if not using_standin_tools():
        closed_states = {"verified", "failed", "compensated", "expired", "withdrawn"}
        try:
            with tenancy.use(principal):
                for rop in await transactions_public.list_operations(booking_ref=booking_ref):
                    if rop.state not in closed_states:
                        open_by_id[rop.id] = {
                            "id": rop.id,
                            "type": rop.type,
                            "state": rop.state,
                            "booking_ref": rop.booking_ref,
                        }
        except ProblemError:
            pass
    ctx_data.open_operations = list(open_by_id.values())

    state.context[issue.id] = ctx_data


async def _gather_all_resolved_context(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    principal: Principal,
    tools: Mapping[str, ToolSpec],
) -> None:
    for issue in state.issues:
        ref = state.booking_ref_by_issue.get(issue.id)
        if ref and issue.id not in state.context:
            await _gather_issue_context(
                state,
                hooks,
                principal=principal,
                tools=tools,
                issue=issue,
                booking_ref=ref,
            )


async def _select_actionable_and_route(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    principal: Principal,
    tools: Mapping[str, ToolSpec],
) -> CaseFile:
    """Gather context for all resolved issues, pick the first cancellation if any, and route to plan or handoff."""
    await _gather_all_resolved_context(state, hooks, principal=principal, tools=tools)

    # shortcut: one transactional operation executes per run; additional ones hand off until sequenced
    actionable_requests = TRANSACTIONAL_REQUESTS
    actionable: CaseIssue | None = None
    for issue in state.issues:
        if issue.explicit_request in actionable_requests and issue.id in state.booking_ref_by_issue:
            actionable = issue
            break

    state.actionable_issue_id = actionable.id if actionable is not None else None

    has_plannable_issue = False
    for issue in state.issues:
        ref = state.booking_ref_by_issue.get(issue.id)
        if not ref:
            continue
        if issue.explicit_request in actionable_requests and actionable is not None and issue.id != actionable.id:
            if issue.id not in state.handoff_reasons_by_issue:
                label = "cancellation" if issue.explicit_request in ("cancel_booking", "cancel_item") else "amendment"
                state.handoff_reasons_by_issue[issue.id] = (
                    f"Additional {label} request queued for follow-up by an operations specialist."
                )
            continue
        pb = playbook_for_intent(issue.intent_code)
        if pb is not None:
            has_plannable_issue = True
            issue.status = "investigating"
            await persistence.upsert_issue(principal, issue)
        elif issue.id not in state.handoff_reasons_by_issue:
            label = issue.intent_code.replace("_", " ")
            state.handoff_reasons_by_issue[issue.id] = (
                f"Request ({label}) requires follow-up by an operations specialist."
            )

    if has_plannable_issue:
        state.route = "continue"
        return state

    if len(state.issues) == 1:
        only = state.issues[0]
        state.handoff_reason = state.handoff_reasons_by_issue.get(only.id) or (
            f"Request intent '{only.intent_code}' has no automated playbook."
        )
    else:
        state.handoff_reason = "None of the identified requests can be handled automatically."
    state.route = "handoff"
    return state


async def _clear_missing_field(
    principal: Principal,
    state: CaseFile,
    hooks: NodeHooks,
    issue: CaseIssue,
    field: str,
) -> None:
    if field not in issue.missing:
        return
    issue.missing = [m for m in issue.missing if m != field]
    await persistence.upsert_issue(principal, issue)
    hooks.emit(state.session_id, IssueIdentifiedEvent(data=issue))


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    principal = state.principal.to_principal()
    state.stage = "resolve_context"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="resolve_context")))

    if await handoff_composer.check_wall_clock(state, hooks, stage="resolve_context"):
        return state

    tools = tools_for_runtime()
    ambiguous_issues: list[CaseIssue] = []
    missing_issues: list[CaseIssue] = []

    for issue in state.issues:
        outcome = await _resolve_single_issue(state, hooks, principal=principal, tools=tools, issue=issue)
        if outcome == "resolved":
            # The model may list the reference as missing when the agency named the travellers instead.
            await _clear_missing_field(principal, state, hooks, issue, "booking_ref")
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
            target.ambiguities = [b.ref for b in candidates]
        else:
            state.clarify_mode = "missing"
            if "booking_ref" not in target.missing:
                target.missing.append("booking_ref")

        question = conversation.compose(
            state,
            [ReplyPart(kind="clarify", issue_id=target.id, data={"mode": state.clarify_mode})],
        )

        if not state.clarify_prompted and question not in state.answered_questions:
            sent = await conversation.say(
                state,
                hooks,
                question,
                key="clarify",
                template_fallback=question,
                stage="resolve_context",
                is_question=True,
            )
            if sent is None:
                if state.route == "handoff":
                    return state
                state.handoff_reasons_by_issue.setdefault(
                    target.id,
                    "Booking details could not be clarified automatically; handed off to an operations specialist.",
                )
                return await _select_actionable_and_route(state, hooks, principal=principal, tools=tools)
            state.open_questions = [question]
            state.clarify_prompted = True
            target.status = "awaiting_user"
            await persistence.upsert_issue(principal, target)
            await persistence.update_session_status(principal, state.session_id, "waiting_user")
            await persistence.register_wait(principal, state.run_id, "user", f"clarify:{state.run_id}")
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

        state.handoff_reasons_by_issue.setdefault(
            target.id,
            "Booking details could not be clarified automatically; handed off to an operations specialist.",
        )
        return await _select_actionable_and_route(state, hooks, principal=principal, tools=tools)

    # If a resolved amendment is missing what to change to (room category, corrected spelling), ask once.
    missing_detail_targets = [
        issue
        for issue in state.issues
        if issue.id in state.booking_ref_by_issue and MISSING_DETAIL.get(issue.intent_code) in issue.missing
    ]
    if missing_detail_targets and not state.clarify_prompted:
        target = missing_detail_targets[0]
        state.clarify_issue_id = target.id
        state.clarify_mode = "missing_detail"
        question = conversation.compose(
            state,
            [ReplyPart(kind="clarify", issue_id=target.id, data={"mode": "missing_detail"})],
        )
        if question not in state.answered_questions:
            sent = await conversation.say(
                state,
                hooks,
                question,
                key="clarify",
                template_fallback=question,
                stage="resolve_context",
                is_question=True,
            )
            if sent is None:
                if state.route == "handoff":
                    return state
                state.handoff_reasons_by_issue.setdefault(
                    target.id,
                    "The missing detail could not be clarified automatically; handed off to operations.",
                )
                return await _select_actionable_and_route(state, hooks, principal=principal, tools=tools)
            state.open_questions = [question]
            state.clarify_prompted = True
            target.status = "awaiting_user"
            await persistence.upsert_issue(principal, target)
            await persistence.update_session_status(principal, state.session_id, "waiting_user")
            await persistence.register_wait(principal, state.run_id, "user", f"clarify:{state.run_id}")
            hooks.emit(
                state.session_id,
                RunWaitingEvent(
                    data=RunWaitingData(
                        run_id=state.run_id,
                        waiting_for="user",
                        detail="Waiting for a missing detail",
                    )
                ),
            )
            state.route = "ask"
            return state

    return await _select_actionable_and_route(state, hooks, principal=principal, tools=tools)


async def apply_answer(state: CaseFile, answer: str, hooks: NodeHooks) -> CaseFile:
    """Resolve the clarifying question with the user's reply (runs in await_clarify after interrupt)."""
    if await handoff_composer.check_wall_clock(state, hooks, stage="resolve_context"):
        return state
    principal = state.principal.to_principal()
    tools = tools_for_runtime()
    issue = state.get_issue(state.clarify_issue_id) or (state.issues[0] if state.issues else None)
    state.clarify_answer = answer
    for q in state.open_questions:
        if q not in state.answered_questions:
            state.answered_questions.append(q)
    state.open_questions = []
    await persistence.resolve_wait(principal, f"clarify:{state.run_id}")
    await persistence.update_session_status(principal, state.session_id, "active")

    if issue is None:
        state.route = "handoff"
        state.handoff_reason = "No open issue found for clarification."
        return state

    if state.clarify_mode == "missing_detail":
        cleaned_answer = answer.strip()
        detail = MISSING_DETAIL.get(issue.intent_code, "target_room_type")
        if detail == "corrected_name":
            cleaned_answer = reasoner.corrected_name_from_answer(cleaned_answer) or ""
        if not cleaned_answer:
            state.handoff_reasons_by_issue[issue.id] = (
                "No room category or detail was provided for the requested change."
                if detail == "target_room_type"
                else "The corrected spelling of the traveller's name was not provided."
            )
        else:
            issue.missing = [m for m in issue.missing if m != detail]
            if detail == "corrected_name" and cleaned_answer not in issue.entities.traveller_names:
                issue.entities.traveller_names.append(cleaned_answer)
            detail_tag = f"(requested detail: {cleaned_answer})"
            if detail_tag not in issue.summary:
                issue.summary = f"{issue.summary} {detail_tag}".strip()
            issue.status = "investigating"
            await persistence.upsert_issue(principal, issue)
            hooks.emit(state.session_id, IssueIdentifiedEvent(data=issue))
    elif state.clarify_mode == "disambiguate":
        candidates = state.candidates_by_issue.get(issue.id, [])
        chosen = _match_candidate_from_answer(answer, candidates)
        if chosen is None:
            state.handoff_reasons_by_issue[issue.id] = (
                "Could not unambiguously match your reply to one of the candidate bookings."
            )
        else:
            state.bookings[chosen.ref] = chosen
            state.booking_ref_by_issue[issue.id] = chosen.ref
            issue.entities.booking_refs = [chosen.ref]
            issue.missing = [m for m in issue.missing if m != "booking_ref"]
            issue.ambiguities = []
            issue.status = "investigating"
            await persistence.upsert_issue(principal, issue)
            hooks.emit(state.session_id, IssueIdentifiedEvent(data=issue))
    else:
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

        outcome = await _resolve_single_issue(state, hooks, principal=principal, tools=tools, issue=issue)
        if outcome == "resolved":
            issue.missing = [m for m in issue.missing if m != "booking_ref"]
            issue.status = "investigating"
            await persistence.upsert_issue(principal, issue)
            hooks.emit(state.session_id, IssueIdentifiedEvent(data=issue))
        elif issue.id not in state.handoff_reasons_by_issue:
            state.handoff_reasons_by_issue[issue.id] = "Could not identify a single matching booking from your reply."

    return await _select_actionable_and_route(state, hooks, principal=principal, tools=tools)
