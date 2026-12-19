"""Ticket integration helpers for M1-14: one ticket per issue, case group, notes, status, timeline, routing hints."""

from __future__ import annotations

import re
from typing import Literal

from opsdesk.agent import handoff_composer, persistence, registry
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.events import StepCompletedEvent
from opsdesk.agent.nodes import NodeHooks, deterministic_id
from opsdesk.agent.schemas import CaseIssue, Stage
from opsdesk.agent.standins import tools_for_runtime
from opsdesk.core.ids import BOOKING_REF_PATTERN, is_id
from opsdesk.core.time import now

_BOOKING_REF_RE = re.compile(BOOKING_REF_PATTERN)

_VALID_INTENT_CODES: frozenset[str] = frozenset(
    {
        "cancellation",
        "cancellation_waiver",
        "amendment_dates",
        "amendment_name",
        "amendment_room",
        "refund_status",
        "refund_dispute",
        "reconfirmation",
        "special_request",
        "special_assistance",
        "no_show",
        "overbooking_relocation",
        "payment_issue",
        "invoice_request",
        "disruption_flight",
        "disruption_advisory",
        "supplier_complaint",
    }
)

TicketStatus = Literal["new", "open", "pending", "escalated", "resolved", "closed"]


def _priority_for_issue(state: CaseFile, issue: CaseIssue | None) -> Literal["p1", "p2"] | None:
    """Derive a priority hint when urgency is clear; otherwise let cases.create_ticket compute default_priority."""
    if issue is None:
        return None
    ref = state.booking_ref_by_issue.get(issue.id)
    booking = state.bookings.get(ref) if ref else None
    if booking is not None:
        hours_until_ci = (booking.check_in - now()).total_seconds() / 3600.0
        if -12.0 <= hours_until_ci <= 24.0:
            return "p1"
        has_critical_advisory = any(
            f.issue_id == issue.id
            and f.source.kind == "official_advisory"
            and str(f.data.get("severity") or "").lower() == "critical"
            for f in state.findings
        )
        if has_critical_advisory and hours_until_ci <= 72.0:
            return "p1"
        if 24.0 < hours_until_ci <= 48.0 and issue.intent_code in {
            "cancellation",
            "cancellation_waiver",
            "amendment_dates",
            "disruption_flight",
            "disruption_advisory",
        }:
            return "p2"
    if issue.intent_code == "refund_status" and issue.id in state.refund_results:
        sla_days = int(state.policy_rules.get("refund.sla.days", 7))
        refunds = state.refund_results[issue.id].get("refunds", [])
        if any(int(rf.get("age_days", 0)) > sla_days for rf in refunds):
            return "p2"
    return None


def _default_description(state: CaseFile, issue: CaseIssue | None) -> str:
    if issue is None:
        first_user = next((m.content for m in state.messages if m.role == "user"), "Agency request")
        return first_user[:1000]
    ref = state.booking_ref_by_issue.get(issue.id)
    booking = state.bookings.get(ref) if ref else None
    parts: list[str] = [issue.summary]
    if ref and booking is not None:
        parts.append(f"Booking {ref} ({booking.hotel}, {booking.city}).")
    elif ref:
        parts.append(f"Booking {ref}.")
    return " ".join(parts)[:1000]


async def ensure_ticket(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    issue: CaseIssue | None,
    stage: Stage,
    description: str | None = None,
    tags: list[str] | None = None,
) -> str | None:
    """Create a real assistant ticket for `issue` if it does not already have one (idempotent per issue)."""
    if issue is not None and issue.ticket_id:
        return issue.ticket_id

    principal = state.principal.to_principal()
    ordinal_key = str(issue.ordinal) if issue is not None else "0"
    ref = state.booking_ref_by_issue.get(issue.id) if issue is not None else None
    booking = state.bookings.get(ref) if ref else None

    title = (issue.summary.strip() if issue is not None and issue.summary.strip() else "Agency request")[:200]
    raw_desc = (description if description is not None else _default_description(state, issue)).strip()
    body = (raw_desc or title)[:1000]

    arguments: dict[str, object] = {
        "title": title,
        "description": body,
    }
    if is_id(state.session_id):
        arguments["case_group_id"] = state.session_id
    if issue is not None and issue.intent_code in _VALID_INTENT_CODES:
        arguments["intent_code"] = issue.intent_code
    if ref is not None and _BOOKING_REF_RE.match(ref):
        arguments["booking_ref"] = ref
    if booking is not None and booking.item_ids:
        first_item = booking.item_ids[0]
        if is_id(first_item):
            arguments["booking_item_id"] = first_item
    priority = _priority_for_issue(state, issue)
    if priority is not None:
        arguments["priority"] = priority
    doc_ids = list(
        dict.fromkeys(doc_id for m in state.messages for doc_id in m.attachment_document_ids if is_id(doc_id))
    )
    if doc_ids:
        arguments["attachment_document_ids"] = doc_ids[:20]
    if tags:
        arguments["tags"] = tags[:20]

    call = await registry.execute(
        "cases.create_ticket",
        arguments,
        principal=principal,
        stage=stage,
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "ticket", ordinal_key),
        session_id=state.session_id,
        tools=tools_for_runtime(),
    )
    state.steps.append(call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=call.step))

    ticket_id = getattr(call.result.data, "id", None) if call.result.ok else None
    if not isinstance(ticket_id, str):
        return None

    if issue is not None:
        issue.ticket_id = ticket_id
        await persistence.upsert_issue(principal, issue)
    await persistence.append_session_ticket_ids(principal, state.session_id, [ticket_id])
    return ticket_id


async def add_note(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    ticket_id: str | None,
    body: str,
    stage: Stage,
    key: str,
    kind: Literal["internal", "public"] = "internal",
) -> bool:
    """Append an internal note (or public message) to a ticket; automatically logs a timeline entry."""
    if not ticket_id or not body.strip():
        return False
    principal = state.principal.to_principal()
    call = await registry.execute(
        "cases.add_message",
        {"ticket_id": ticket_id, "kind": kind, "body": body.strip()[:10_000]},
        principal=principal,
        stage=stage,
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "ticket_note", ticket_id, key),
        session_id=state.session_id,
        ticket_id=ticket_id,
        tools=tools_for_runtime(),
    )
    state.steps.append(call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=call.step))
    return call.result.ok


async def update_status(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    ticket_id: str | None,
    status: TicketStatus,
    stage: Stage,
    key: str,
    reason: str | None = None,
    tags: list[str] | None = None,
) -> bool:
    """Transition a ticket's status (recording a timeline entry).

    Idempotent when already in `status`, skips transitions disallowed by `check_manual_status`
    (e.g. escalated/closed tickets), and bridges `new -> open -> pending` cleanly.
    """
    if not ticket_id:
        return False
    principal = state.principal.to_principal()
    tools = tools_for_runtime()

    get_call = await registry.execute(
        "cases.get_ticket",
        {"ticket_id": ticket_id},
        principal=principal,
        stage=stage,
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "ticket_get", ticket_id, key),
        session_id=state.session_id,
        ticket_id=ticket_id,
        tools=tools,
    )
    state.steps.append(get_call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, get_call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=get_call.step))
    current_status = getattr(get_call.result.data, "status", None) if get_call.result.ok else None

    if current_status == status:
        return True
    if current_status in ("closed", "escalated"):
        return False
    if current_status == "resolved" and status in ("open", "pending"):
        return False

    if status == "pending" and current_status == "new":
        open_call = await registry.execute(
            "cases.update_ticket",
            {"ticket_id": ticket_id, "status": "open", "reason": "Assistant actively working issue"},
            principal=principal,
            stage=stage,
            run_id=state.run_id,
            step_id=deterministic_id("stp", state.run_id, "ticket_open", ticket_id, key),
            session_id=state.session_id,
            ticket_id=ticket_id,
            tools=tools,
        )
        state.steps.append(open_call.step)
        state.step_counter += 1
        await persistence.upsert_step(principal, open_call.step)
        hooks.emit(state.session_id, StepCompletedEvent(data=open_call.step))
        if not open_call.result.ok:
            return False

    args: dict[str, object] = {"ticket_id": ticket_id, "status": status}
    clean_reason = reason.strip()[:1000] if reason else ""
    if clean_reason:
        args["reason"] = clean_reason
    if tags is not None:
        args["tags"] = tags[:20]

    call = await registry.execute(
        "cases.update_ticket",
        args,
        principal=principal,
        stage=stage,
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "ticket_status", ticket_id, key),
        session_id=state.session_id,
        ticket_id=ticket_id,
        tools=tools,
    )
    state.steps.append(call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=call.step))
    return call.result.ok


async def route_with_hints(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    issue: CaseIssue | None,
    ticket_id: str | None,
    stage: Stage,
    key: str = "route",
) -> bool:
    """Route a ticket via `cases.route_ticket` with derived `RoutingHints` (`skill`, `region`)."""
    if not ticket_id:
        return False
    principal = state.principal.to_principal()
    hints = handoff_composer.routing_hints_for_issue(state, issue)
    args: dict[str, object] = {"ticket_id": ticket_id}
    if hints:
        args["hints"] = hints
    call = await registry.execute(
        "cases.route_ticket",
        args,
        principal=principal,
        stage=stage,
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "route", ticket_id, key),
        session_id=state.session_id,
        ticket_id=ticket_id,
        tools=tools_for_runtime(),
    )
    state.steps.append(call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=call.step))
    return call.result.ok
