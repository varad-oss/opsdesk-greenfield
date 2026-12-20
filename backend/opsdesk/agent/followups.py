"""Follow-up job runner and scheduling helpers (M1-17, contract §8.10, §10.2, §11.2)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Literal, cast

import structlog

from opsdesk.agent import adapters, persistence, registry
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.events import AgentFollowupDue, StepCompletedEvent
from opsdesk.agent.nodes import NodeHooks, deterministic_id, format_inr
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.schemas import AgentRun, FollowUp, RunStatus, Stage
from opsdesk.agent.standins import tools_for_runtime
from opsdesk.core import db, events, tenancy
from opsdesk.core.events import EventEnvelope
from opsdesk.core.money import Money
from opsdesk.core.tenancy import STAFF_ROLES, Principal, Role
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef, SourceRef
from opsdesk.platform import public as platform

log = structlog.get_logger(__name__)

FOLLOW_UP_JOB_KIND = "agent.follow_up"
FollowUpCheck = Literal["refund_status", "waiver_answer", "reconfirmation", "custom"]
MAX_REFUND_FOLLOW_UPS = 3

_ALLOWED_TOOL_ROLES: frozenset[str] = frozenset(STAFF_ROLES) | {"agency_user"}
_TERMINAL_ERROR_CODES: frozenset[str] = frozenset({"not_found", "forbidden"})


def policy_int(rules: dict[str, Any], code: str, default: int, *, minimum: int = 1) -> int:
    """Safely parse a positive integer policy rule with fallback."""
    raw = rules.get(code)
    if isinstance(raw, bool) or raw is None:
        return max(minimum, default)
    if isinstance(raw, int):
        return max(minimum, raw)
    if isinstance(raw, (float, str)):
        try:
            return max(minimum, int(raw))
        except ValueError:
            return max(minimum, default)
    return max(minimum, default)


def _acting_principal(payload: dict[str, Any], follow_up: FollowUp) -> Principal:
    """Reconstruct the least-privileged principal for tool calls, preserving agency isolation."""
    agency_id = payload.get("agency_id") if isinstance(payload.get("agency_id"), str) else None
    user_id = payload.get("requested_by_user_id") if isinstance(payload.get("requested_by_user_id"), str) else None
    raw_role = payload.get("requested_by_role")
    display_name = str(payload.get("requested_by_name") or follow_up.created_by.get("display_name") or "OpsDesk")

    if isinstance(raw_role, str) and raw_role in _ALLOWED_TOOL_ROLES:
        role = cast(Role, raw_role)
        return Principal(user_id=user_id, role=role, agency_id=agency_id, display_name=display_name)
    if agency_id:
        return Principal(user_id=user_id, role="agency_user", agency_id=agency_id, display_name=display_name)
    return Principal(user_id=user_id, role="ops_agent", agency_id=None, display_name=display_name)


def _extract_refund_items(data: Any) -> list[dict[str, Any]]:
    adapted = adapters.to_refunds_list(data)
    if adapted is not None:
        return adapted
    raw_list: Any = None
    if hasattr(data, "items"):
        raw_list = data.items
    elif isinstance(data, dict):
        raw_list = data.get("refunds") or data.get("items") or []
    elif isinstance(data, list):
        raw_list = data
    if not isinstance(raw_list, list):
        return []

    out: list[dict[str, Any]] = []
    for item in raw_list:
        if hasattr(item, "model_dump"):
            out.append(item.model_dump(mode="json"))
        elif isinstance(item, dict):
            out.append(dict(item))
    return out


def _format_refund_amount(refund: dict[str, Any]) -> str:
    raw_amt = refund.get("amount")
    if isinstance(raw_amt, dict) and isinstance(raw_amt.get("amount_minor"), int):
        return format_inr(Money(amount_minor=raw_amt["amount_minor"], currency=str(raw_amt.get("currency", "INR"))))
    return "the refund amount"


async def _exec_and_record(
    name: str,
    arguments: dict[str, Any],
    *,
    principal: Principal,
    agency_id: str | None,
    stage: Stage,
    run_id: str,
    step_key: str,
    session_id: str | None,
    ticket_id: str,
) -> registry.ToolCall:
    call = await registry.execute(
        name,
        arguments,
        principal=principal,
        stage=stage,
        run_id=run_id,
        step_id=deterministic_id("stp", run_id, step_key),
        session_id=session_id,
        ticket_id=ticket_id,
        tools=tools_for_runtime(),
    )
    await persistence.upsert_step(principal, call.step, agency_id=agency_id)
    return call


async def _add_ticket_note(
    *,
    principal: Principal,
    agency_id: str | None,
    run_id: str,
    session_id: str | None,
    ticket_id: str,
    body: str,
    step_key: str,
) -> bool:
    call = await _exec_and_record(
        "cases.add_message",
        {"ticket_id": ticket_id, "kind": "internal", "body": body.strip()[:10_000]},
        principal=principal,
        agency_id=agency_id,
        stage="execute",
        run_id=run_id,
        step_key=step_key,
        session_id=session_id,
        ticket_id=ticket_id,
    )
    return call.result.ok


async def _resolve_ticket_if_open(
    *,
    principal: Principal,
    agency_id: str | None,
    run_id: str,
    session_id: str | None,
    ticket_id: str,
    current_status: str | None,
    reason: str,
    step_key: str,
) -> bool:
    if current_status in ("resolved", "closed", "escalated"):
        return False
    call = await _exec_and_record(
        "cases.update_ticket",
        {"ticket_id": ticket_id, "status": "resolved", "reason": reason[:1000]},
        principal=principal,
        agency_id=agency_id,
        stage="execute",
        run_id=run_id,
        step_key=step_key,
        session_id=session_id,
        ticket_id=ticket_id,
    )
    return call.result.ok


async def _handoff_follow_up(
    *,
    principal: Principal,
    agency_id: str | None,
    run_id: str,
    session_id: str | None,
    ticket_id: str,
    ticket_status: str | None = None,
    intent: str,
    booking_ref: str | None,
    reason: str,
    sources: list[SourceRef],
    current_state: str,
    recommended_next_step: str,
) -> None:
    brief_call = await _exec_and_record(
        "agent.create_handoff_brief",
        {
            "ticket_id": ticket_id,
            "session_id": session_id,
            "intent": intent,
            "bookings": [booking_ref] if booking_ref else [],
            "evidence": [s.model_dump(mode="json") for s in sources],
            "sources_checked": [s.model_dump(mode="json") for s in sources],
            "policies": [],
            "calculations": [],
            "actions_taken": [f"Executed scheduled follow-up check ({intent})."],
            "current_state": current_state,
            "unresolved": [reason],
            "recommended_next_steps": [recommended_next_step],
            "confidence": 0.75,
        },
        principal=principal,
        agency_id=agency_id,
        stage="handoff",
        run_id=run_id,
        step_key="handoff_brief",
        session_id=session_id,
        ticket_id=ticket_id,
    )
    if ticket_status in ("resolved", "closed"):
        return
    brief_id = getattr(brief_call.result.data, "id", None) if brief_call.result.ok else None
    esc_args: dict[str, Any] = {"ticket_id": ticket_id, "reason": reason[:1000]}
    if isinstance(brief_id, str):
        esc_args["brief_id"] = brief_id
    esc_call = await _exec_and_record(
        "cases.escalate_ticket",
        esc_args,
        principal=principal,
        agency_id=agency_id,
        stage="handoff",
        run_id=run_id,
        step_key="escalate",
        session_id=session_id,
        ticket_id=ticket_id,
    )
    if not esc_call.result.ok:
        await _exec_and_record(
            "cases.route_ticket",
            {"ticket_id": ticket_id},
            principal=principal,
            agency_id=agency_id,
            stage="handoff",
            run_id=run_id,
            step_key="route",
            session_id=session_id,
            ticket_id=ticket_id,
        )


async def _notify_recipients(
    *,
    recipients: list[str],
    follow_up: FollowUp,
    title: str,
    body: str,
    agency_id: str | None,
    principal: Principal,
    session_id: str | None,
) -> None:
    unique = [uid for uid in dict.fromkeys(recipients) if uid]
    if not unique:
        return
    link = (
        f"/agency/assist/{session_id}"
        if principal.role == "agency_user" and session_id
        else f"/ops/tickets/{follow_up.ticket_id}"
    )
    with tenancy.use(tenancy.system_principal(agency_id)):
        await platform.notify(
            unique,
            "agent.followup.due",
            {
                "title": title,
                "body": body,
                "link": link,
                "follow_up_id": follow_up.id,
                "ticket_id": follow_up.ticket_id,
                "check": follow_up.check,
            },
        )


async def run_follow_up_job(payload: dict[str, Any]) -> None:
    """Platform job handler for `agent.follow_up` (re-check, update ticket, notify, resume or hand off)."""
    follow_up_id = str(payload.get("follow_up_id") or "")
    if not follow_up_id:
        return
    agency_id = payload.get("agency_id") if isinstance(payload.get("agency_id"), str) else None
    session_id = payload.get("session_id") if isinstance(payload.get("session_id"), str) else None
    sys_principal = tenancy.system_principal(agency_id)

    follow_up = await persistence.get_follow_up(sys_principal, follow_up_id)
    if follow_up is None or follow_up.state != "scheduled":
        return

    principal = _acting_principal(payload, follow_up)
    ticket_id = follow_up.ticket_id
    run_id = deterministic_id("run", "fup", follow_up.id)
    started_at = now()

    await persistence.upsert_run(
        principal,
        AgentRun(
            id=run_id,
            session_id=session_id,
            ticket_id=ticket_id,
            trigger="follow_up",
            status="running",
            stage="investigate",
            started_at=started_at,
        ),
        agency_id=agency_id,
    )

    ticket_call = await _exec_and_record(
        "cases.get_ticket",
        {"ticket_id": ticket_id},
        principal=principal,
        agency_id=agency_id,
        stage="investigate",
        run_id=run_id,
        step_key="get_ticket",
        session_id=session_id,
        ticket_id=ticket_id,
    )
    if not ticket_call.result.ok or ticket_call.result.data is None:
        err_code = ticket_call.result.error.code if ticket_call.result.error else ""
        if err_code and err_code not in _TERMINAL_ERROR_CODES:
            # Transient error: allow core.jobs to retry with backoff.
            raise RuntimeError(f"Follow-up {follow_up.id} failed to load ticket {ticket_id}: {err_code}")
        await persistence.update_follow_up_state(sys_principal, follow_up.id, "cancelled")
        await persistence.upsert_run(
            principal,
            AgentRun(
                id=run_id,
                session_id=session_id,
                ticket_id=ticket_id,
                trigger="follow_up",
                status="completed",
                stage="done",
                started_at=started_at,
                ended_at=now(),
            ),
            agency_id=agency_id,
        )
        return

    ticket = ticket_call.result.data
    booking_ref = getattr(ticket, "booking_ref", None)
    ticket_status = getattr(ticket, "status", None)
    ticket_number = getattr(ticket, "ticket_number", ticket_id)
    case_group_id = getattr(ticket, "case_group_id", None)
    effective_session_id = session_id or (case_group_id if isinstance(case_group_id, str) else None)

    # If the ticket was already resolved/closed before due_at (e.g. waiver arrived early via event),
    # cancel non-refund follow-ups cleanly without posting redundant notes or notifications.
    if ticket_status in ("resolved", "closed") and follow_up.check != "refund_status":
        await persistence.update_follow_up_state(sys_principal, follow_up.id, "cancelled")
        await persistence.upsert_run(
            principal,
            AgentRun(
                id=run_id,
                session_id=effective_session_id,
                ticket_id=ticket_id,
                trigger="follow_up",
                status="completed",
                stage="done",
                started_at=started_at,
                ended_at=now(),
            ),
            agency_id=agency_id,
        )
        return

    with tenancy.use(sys_principal):
        async with db.session() as dbs:
            await events.publish(
                dbs,
                type="agent.followup.due",
                subject=f"follow_up:{follow_up.id}",
                agency_id=agency_id,
                actor=ActorRef.from_principal(principal.as_ai_agent()),
                data=AgentFollowupDue(follow_up_id=follow_up.id, ticket_id=ticket_id, check=follow_up.check),
            )

    recipients: list[str] = []
    for candidate in (
        getattr(ticket, "assignee_id", None),
        getattr(ticket, "requester_id", None),
        payload.get("requested_by_user_id"),
    ):
        if isinstance(candidate, str) and candidate:
            recipients.append(candidate)

    final_status: RunStatus = "completed"
    notif_title = f"Follow-up completed for {ticket_number}"
    notif_body = f"Scheduled {follow_up.check.replace('_', ' ')} check ran for {ticket_number}."

    if follow_up.check == "refund_status":
        final_status, notif_title, notif_body = await _handle_refund_status(
            follow_up=follow_up,
            principal=principal,
            agency_id=agency_id,
            run_id=run_id,
            session_id=effective_session_id,
            ticket_id=ticket_id,
            ticket_number=str(ticket_number),
            ticket_status=ticket_status,
            booking_ref=booking_ref if isinstance(booking_ref, str) else None,
        )
    elif follow_up.check == "waiver_answer":
        final_status, notif_title, notif_body = await _handle_waiver_answer(
            follow_up=follow_up,
            payload=payload,
            principal=principal,
            agency_id=agency_id,
            run_id=run_id,
            session_id=effective_session_id,
            ticket_id=ticket_id,
            ticket_number=str(ticket_number),
            booking_ref=booking_ref if isinstance(booking_ref, str) else None,
        )
    elif follow_up.check == "reconfirmation":
        final_status, notif_title, notif_body = await _handle_reconfirmation(
            follow_up=follow_up,
            principal=principal,
            agency_id=agency_id,
            run_id=run_id,
            session_id=effective_session_id,
            ticket_id=ticket_id,
            ticket_number=str(ticket_number),
            ticket_status=ticket_status,
            booking_ref=booking_ref if isinstance(booking_ref, str) else None,
        )
    else:
        note = f"Scheduled follow-up ({follow_up.id}) is due for {ticket_number}."
        await _add_ticket_note(
            principal=principal,
            agency_id=agency_id,
            run_id=run_id,
            session_id=effective_session_id,
            ticket_id=ticket_id,
            body=note,
            step_key="note_custom",
        )
        notif_title = f"Follow-up due: {ticket_number}"
        notif_body = note

    await _notify_recipients(
        recipients=recipients,
        follow_up=follow_up,
        title=notif_title,
        body=notif_body,
        agency_id=agency_id,
        principal=principal,
        session_id=effective_session_id,
    )
    await persistence.update_follow_up_state(sys_principal, follow_up.id, "done")
    await persistence.upsert_run(
        principal,
        AgentRun(
            id=run_id,
            session_id=effective_session_id,
            ticket_id=ticket_id,
            trigger="follow_up",
            status=final_status,
            stage="done" if final_status == "completed" else "handoff",
            started_at=started_at,
            ended_at=now(),
        ),
        agency_id=agency_id,
    )


async def _handle_refund_status(
    *,
    follow_up: FollowUp,
    principal: Principal,
    agency_id: str | None,
    run_id: str,
    session_id: str | None,
    ticket_id: str,
    ticket_number: str,
    ticket_status: str | None,
    booking_ref: str | None,
) -> tuple[RunStatus, str, str]:
    if not booking_ref:
        note = f"Follow-up ({follow_up.id}) ran for {ticket_number}, but no booking reference is linked."
        await _add_ticket_note(
            principal=principal,
            agency_id=agency_id,
            run_id=run_id,
            session_id=session_id,
            ticket_id=ticket_id,
            body=note,
            step_key="note_no_booking",
        )
        return "completed", f"Follow-up checked: {ticket_number}", note

    refund_call = await _exec_and_record(
        "travel.get_refunds",
        {"booking_ref": booking_ref},
        principal=principal,
        agency_id=agency_id,
        stage="investigate",
        run_id=run_id,
        step_key="get_refunds",
        session_id=session_id,
        ticket_id=ticket_id,
    )
    if not refund_call.result.ok:
        err_code = refund_call.result.error.code if refund_call.result.error else ""
        if err_code not in _TERMINAL_ERROR_CODES:
            raise RuntimeError(f"Follow-up {follow_up.id} failed to fetch refunds for {booking_ref}: {err_code}")

    sla_call = await _exec_and_record(
        "knowledge.get_policy_rule",
        {"code": "refund.sla.days"},
        principal=principal,
        agency_id=agency_id,
        stage="investigate",
        run_id=run_id,
        step_key="get_refund_sla",
        session_id=session_id,
        ticket_id=ticket_id,
    )
    sla_days = 7
    if sla_call.result.ok and sla_call.result.data is not None:
        rule = adapters.to_policy_rule_snapshot(sla_call.result.data)
        raw_val = rule.value if rule is not None else getattr(sla_call.result.data, "value", None)
        if isinstance(raw_val, int) and not isinstance(raw_val, bool):
            sla_days = max(1, raw_val)

    refunds = _extract_refund_items(refund_call.result.data) if refund_call.result.ok else []
    sources = list(refund_call.result.sources) + list(sla_call.result.sources)
    if not refunds:
        note = f"Follow-up re-check for {booking_ref}: no refund record found yet."
        await _add_ticket_note(
            principal=principal,
            agency_id=agency_id,
            run_id=run_id,
            session_id=session_id,
            ticket_id=ticket_id,
            body=note,
            step_key="note_no_refunds",
        )
        return "completed", f"Refund follow-up: {ticket_number}", note

    rf = refunds[0]
    rf_ref = str(rf.get("ref") or "")
    rf_status = str(rf.get("status") or "processing").lower()
    age_days = int(rf.get("age_days") or 0)
    amount_text = _format_refund_amount(rf)

    if rf_status in ("settled", "completed"):
        note = f"Follow-up re-check: refund {rf_ref} ({amount_text}) for {booking_ref} is now {rf_status}."
        await _add_ticket_note(
            principal=principal,
            agency_id=agency_id,
            run_id=run_id,
            session_id=session_id,
            ticket_id=ticket_id,
            body=note,
            step_key="note_refund_settled",
        )
        await _resolve_ticket_if_open(
            principal=principal,
            agency_id=agency_id,
            run_id=run_id,
            session_id=session_id,
            ticket_id=ticket_id,
            current_status=ticket_status,
            reason=f"Refund {rf_ref} {rf_status}",
            step_key="resolve_refund",
        )
        if rf_ref:
            envelope = EventEnvelope(
                id=deterministic_id("evt", "fup", follow_up.id, rf_ref),
                type="travel.refund.status_changed",
                source="agent",
                subject=f"refund:{rf_ref}",
                agency_id=agency_id,
                actor=ActorRef.from_principal(principal.as_ai_agent()),
                time=now(),
                data={"refund_ref": rf_ref, "booking_ref": booking_ref, "to": rf_status, "status": rf_status},
            )
            await get_runtime().resume_on_event(envelope)
        return "completed", f"Refund settled: {ticket_number}", note

    existing_refund_fups = [
        f
        for f in await persistence.list_follow_ups_for_ticket(tenancy.system_principal(agency_id), ticket_id)
        if f.check == "refund_status"
    ]
    if rf_status == "failed" or age_days > sla_days or len(existing_refund_fups) >= MAX_REFUND_FOLLOW_UPS:
        reason = (
            f"Refund {rf_ref} ({amount_text}) for {booking_ref} is {rf_status} "
            f"({age_days} days elapsed against {sla_days}-day SLA; "
            f"check {len(existing_refund_fups)}/{MAX_REFUND_FOLLOW_UPS})."
        )
        await _add_ticket_note(
            principal=principal,
            agency_id=agency_id,
            run_id=run_id,
            session_id=session_id,
            ticket_id=ticket_id,
            body=f"Follow-up re-check detected escalation trigger: {reason}",
            step_key="note_refund_overdue",
        )
        await _handoff_follow_up(
            principal=principal,
            agency_id=agency_id,
            run_id=run_id,
            session_id=session_id,
            ticket_id=ticket_id,
            ticket_status=ticket_status,
            intent="refund_status",
            booking_ref=booking_ref,
            reason=reason,
            sources=sources,
            current_state=f"Refund {rf_ref} is {rf_status} after {age_days} days.",
            recommended_next_step=f"Chase supplier finance on refund {rf_ref} ({amount_text}) for {booking_ref}.",
        )
        return "handed_off", f"Overdue refund escalated: {ticket_number}", reason

    next_days = max(1, sla_days - age_days)
    next_due = now() + timedelta(days=next_days)
    await _exec_and_record(
        "agent.schedule_follow_up",
        {"ticket_id": ticket_id, "due_at": next_due, "check": "refund_status"},
        principal=principal,
        agency_id=agency_id,
        stage="execute",
        run_id=run_id,
        step_key="reschedule_refund",
        session_id=session_id,
        ticket_id=ticket_id,
    )
    note = (
        f"Follow-up re-check: refund {rf_ref} ({amount_text}) for {booking_ref} is still {rf_status} "
        f"({age_days} days elapsed against {sla_days}-day SLA); next check scheduled in {next_days} day(s)."
    )
    await _add_ticket_note(
        principal=principal,
        agency_id=agency_id,
        run_id=run_id,
        session_id=session_id,
        ticket_id=ticket_id,
        body=note,
        step_key="note_refund_in_progress",
    )
    return "completed", f"Refund status updated: {ticket_number}", note


async def _handle_waiver_answer(
    *,
    follow_up: FollowUp,
    payload: dict[str, Any],
    principal: Principal,
    agency_id: str | None,
    run_id: str,
    session_id: str | None,
    ticket_id: str,
    ticket_number: str,
    booking_ref: str | None,
) -> tuple[RunStatus, str, str]:
    sys_principal = tenancy.system_principal(agency_id)
    waiver_id = payload.get("waiver_id") if isinstance(payload.get("waiver_id"), str) else None
    if not waiver_id and session_id:
        open_waits = await persistence.find_open_waits_for_session(sys_principal, session_id, waiting_for="supplier")
        if open_waits:
            waiver_id = open_waits[0].correlation_key

    if not waiver_id:
        note = f"Follow-up ({follow_up.id}) ran for {ticket_number}: no pending supplier waiver found."
        await _add_ticket_note(
            principal=principal,
            agency_id=agency_id,
            run_id=run_id,
            session_id=session_id,
            ticket_id=ticket_id,
            body=note,
            step_key="note_no_waiver",
        )
        return "completed", f"Waiver follow-up: {ticket_number}", note

    waiver_call = await _exec_and_record(
        "supply.get_waiver",
        {"waiver_id": waiver_id},
        principal=adapters.supply_principal(principal),
        agency_id=agency_id,
        stage="investigate",
        run_id=run_id,
        step_key="get_waiver",
        session_id=session_id,
        ticket_id=ticket_id,
    )
    if not waiver_call.result.ok or waiver_call.result.data is None:
        err_code = waiver_call.result.error.code if waiver_call.result.error else ""
        if err_code and err_code not in _TERMINAL_ERROR_CODES:
            raise RuntimeError(f"Follow-up {follow_up.id} failed to fetch waiver {waiver_id}: {err_code}")
        note = f"Follow-up could not load waiver {waiver_id} for {ticket_number}."
        await _add_ticket_note(
            principal=principal,
            agency_id=agency_id,
            run_id=run_id,
            session_id=session_id,
            ticket_id=ticket_id,
            body=note,
            step_key="note_waiver_missing",
        )
        return "completed", f"Waiver follow-up: {ticket_number}", note

    waiver = waiver_call.result.data
    waiver_state = str(getattr(waiver, "state", "requested")).lower()
    waiver_ref = str(getattr(waiver, "waiver_ref", waiver_id))
    conditions = getattr(waiver, "conditions", None)

    if waiver_state in ("approved", "declined"):
        note = f"Follow-up re-check: supplier waiver {waiver_ref} is {waiver_state}; resuming session."
        await _add_ticket_note(
            principal=principal,
            agency_id=agency_id,
            run_id=run_id,
            session_id=session_id,
            ticket_id=ticket_id,
            body=note,
            step_key="note_waiver_decided",
        )
        envelope = EventEnvelope(
            id=deterministic_id("evt", "fup", follow_up.id, waiver_id),
            type="supply.waiver.decided",
            source="agent",
            subject=f"waiver:{waiver_id}",
            agency_id=agency_id,
            actor=ActorRef.from_principal(principal.as_ai_agent()),
            time=now(),
            data={
                "waiver_id": waiver_id,
                "waiver_ref": waiver_ref,
                "booking_ref": booking_ref,
                "outcome": waiver_state,
                "conditions": conditions,
            },
        )
        await get_runtime().resume_on_event(envelope)
        return "completed", f"Waiver {waiver_state}: {ticket_number}", note

    reason = f"Supplier has not responded to waiver {waiver_ref} (state: {waiver_state}) by the follow-up deadline."
    await _add_ticket_note(
        principal=principal,
        agency_id=agency_id,
        run_id=run_id,
        session_id=session_id,
        ticket_id=ticket_id,
        body=f"Follow-up re-check: {reason} Escalating for human follow-up.",
        step_key="note_waiver_silent",
    )
    await _handoff_follow_up(
        principal=principal,
        agency_id=agency_id,
        run_id=run_id,
        session_id=session_id,
        ticket_id=ticket_id,
        intent="cancellation_waiver",
        booking_ref=booking_ref,
        reason=reason,
        sources=list(waiver_call.result.sources),
        current_state=f"Supplier waiver {waiver_ref} remains {waiver_state} past SLA.",
        recommended_next_step=f"Contact supplier directly regarding waiver {waiver_ref}.",
    )
    await persistence.resolve_wait(sys_principal, waiver_id)
    await persistence.update_issue_status_by_ticket(sys_principal, ticket_id, "handed_off")
    if session_id:
        await persistence.update_session_status(sys_principal, session_id, "active")
    return "handed_off", f"Supplier silent on waiver: {ticket_number}", reason


async def _handle_reconfirmation(
    *,
    follow_up: FollowUp,
    principal: Principal,
    agency_id: str | None,
    run_id: str,
    session_id: str | None,
    ticket_id: str,
    ticket_number: str,
    ticket_status: str | None,
    booking_ref: str | None,
) -> tuple[RunStatus, str, str]:
    if not booking_ref:
        note = f"Follow-up ({follow_up.id}) ran for {ticket_number}, but no booking reference is linked."
        await _add_ticket_note(
            principal=principal,
            agency_id=agency_id,
            run_id=run_id,
            session_id=session_id,
            ticket_id=ticket_id,
            body=note,
            step_key="note_no_booking",
        )
        return "completed", f"Reconfirmation follow-up: {ticket_number}", note

    reconf_call = await _exec_and_record(
        "supply.reconfirm_booking",
        {"booking_ref": booking_ref},
        principal=adapters.supply_principal(principal),
        agency_id=agency_id,
        stage="investigate",
        run_id=run_id,
        step_key="reconfirm_booking",
        session_id=session_id,
        ticket_id=ticket_id,
    )
    if not reconf_call.result.ok:
        err_code = reconf_call.result.error.code if reconf_call.result.error else ""
        if err_code not in _TERMINAL_ERROR_CODES:
            raise RuntimeError(f"Follow-up {follow_up.id} failed to reconfirm {booking_ref}: {err_code}")
    data = reconf_call.result.data if reconf_call.result.ok else None
    status = str(getattr(data, "status", "pending")).lower() if data is not None else "pending"
    conf_no = getattr(data, "hotel_confirmation_no", None) if data is not None else None

    if status == "confirmed" and conf_no:
        note = f"Follow-up re-check: booking {booking_ref} reconfirmed with supplier (confirmation {conf_no})."
        await _add_ticket_note(
            principal=principal,
            agency_id=agency_id,
            run_id=run_id,
            session_id=session_id,
            ticket_id=ticket_id,
            body=note,
            step_key="note_reconfirmed",
        )
        await _resolve_ticket_if_open(
            principal=principal,
            agency_id=agency_id,
            run_id=run_id,
            session_id=session_id,
            ticket_id=ticket_id,
            current_status=ticket_status,
            reason=f"Reconfirmed with supplier ({conf_no})",
            step_key="resolve_reconfirm",
        )
        return "completed", f"Booking reconfirmed: {ticket_number}", note

    reason = f"Booking {booking_ref} is still not confirmed on follow-up re-check (status: {status})."
    await _add_ticket_note(
        principal=principal,
        agency_id=agency_id,
        run_id=run_id,
        session_id=session_id,
        ticket_id=ticket_id,
        body=reason,
        step_key="note_reconfirm_pending",
    )
    await _handoff_follow_up(
        principal=principal,
        agency_id=agency_id,
        run_id=run_id,
        session_id=session_id,
        ticket_id=ticket_id,
        ticket_status=ticket_status,
        intent="reconfirmation",
        booking_ref=booking_ref,
        reason=reason,
        sources=list(reconf_call.result.sources),
        current_state=f"Reconfirmation status is {status}.",
        recommended_next_step=f"Contact hotel/supplier to obtain confirmation number for {booking_ref}.",
    )
    return "handed_off", f"Reconfirmation pending: {ticket_number}", reason


async def schedule_for_issue(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    ticket_id: str | None,
    due_at: datetime,
    check: FollowUpCheck,
    stage: Stage,
    key: str,
) -> FollowUp | None:
    """Schedule a follow-up via `agent.schedule_follow_up` and record the step in the trace."""
    if not ticket_id:
        return None
    principal = state.principal.to_principal()
    call = await registry.execute(
        "agent.schedule_follow_up",
        {"ticket_id": ticket_id, "due_at": due_at, "check": check},
        principal=principal,
        stage=stage,
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "followup", ticket_id, key),
        session_id=state.session_id,
        ticket_id=ticket_id,
        tools=tools_for_runtime(),
    )
    state.steps.append(call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=call.step))
    if call.result.ok and isinstance(call.result.data, FollowUp):
        return call.result.data
    return None
