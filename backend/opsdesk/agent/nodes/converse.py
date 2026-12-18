"""Converse stage: hand off secondary issues, build per-issue reply from quote data, and request consent."""

from __future__ import annotations

import time

from opsdesk.agent import persistence
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.events import (
    AssistantMessageEvent,
    ConsentRequestedEvent,
    RunWaitingData,
    RunWaitingEvent,
    StageChangedData,
    StageChangedEvent,
    StepCompletedEvent,
)
from opsdesk.agent.nodes import NodeHooks, deterministic_id, format_inr, handoff
from opsdesk.agent.schemas import AgentMessage, AgentStep, ConsentRequest
from opsdesk.core.time import now


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    started = time.perf_counter()
    principal = state.principal.to_principal()
    state.stage = "converse"

    issue = state.actionable_issue()
    ref = state.actionable_booking_ref()
    op = state.operations[-1] if state.operations else None
    booking = state.bookings.get(ref) if ref else None
    if ref is None or issue is None or op is None or booking is None:
        state.route = "handoff"
        state.handoff_reason = "Missing quote or booking state before consent."
        return state

    quote = op.quote
    cr_id = deterministic_id("crq", state.run_id, op.id)

    if not state.consent_prompted:
        hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="converse")))

        # Hand off all non-actionable issues with one HandoffBrief each before pausing for consent.
        if len(state.issues) > 1:
            await handoff.handoff_secondary_issues(state, hooks, stage="converse")

        charge_text = format_inr(quote.breakdown.charge)
        refund_text = format_inr(quote.breakdown.refund)
        travellers = ", ".join(booking.travellers)

        summary_text = (
            f"Cancel {ref} ({booking.hotel}, {booking.city}) under '{quote.policy_tier_label}' tier: "
            f"charge {charge_text}, refund {refund_text}."
        )
        consent = ConsentRequest(
            id=cr_id,
            session_id=state.session_id,
            issue_id=issue.id,
            operation_id=op.id,
            quote_hash=quote.quote_hash,
            summary_text=summary_text,
            charge=quote.breakdown.charge,
            state="pending",
            created_at=now(),
        )
        state.consent_requests = [c for c in state.consent_requests if c.id != cr_id] + [consent]
        await persistence.upsert_consent_request(principal, consent)

        if len(state.issues) == 1:
            reply_text = (
                f"Booking {ref} ({booking.hotel}, {booking.city}; travellers: {travellers}) is in the "
                f"'{quote.policy_tier_label}' cancellation tier. Cancelling now incurs a charge of {charge_text} "
                f"and refunds {refund_text}. Please review and approve or decline the consent card to proceed."
            )
        else:
            lines: list[str] = []
            for item in state.issues:
                if item.id == issue.id:
                    lines.append(
                        f"{item.ordinal}. Booking {ref} ({booking.hotel}, {booking.city}; travellers: {travellers}): "
                        f"'{quote.policy_tier_label}' cancellation tier — charge {charge_text}, refund {refund_text}. "
                        "Please review and approve or decline the consent card to proceed."
                    )
                else:
                    lines.append(handoff.format_issue_handoff_line(state, item))
            reply_text = "\n".join(lines)

        reply = AgentMessage(
            id=deterministic_id("amsg", state.run_id, "converse"),
            session_id=state.session_id,
            role="assistant",
            content=reply_text,
            created_at=now(),
            run_id=state.run_id,
        )
        state.messages.append(reply)
        await persistence.add_message(principal, reply)

        issue.status = "awaiting_user"
        await persistence.upsert_issue(principal, issue)
        await persistence.update_session_status(principal, state.session_id, "waiting_user")
        await persistence.register_wait(principal, state.run_id, "user", cr_id)

        step = AgentStep(
            id=deterministic_id("stp", state.run_id, "converse", issue.id),
            run_id=state.run_id,
            stage="converse",
            kind="decision",
            name="converse",
            summary=f"Presented cancellation quote ({charge_text}) and requested consent {cr_id}",
            status="ok",
            latency_ms=round((time.perf_counter() - started) * 1000),
            at=now(),
        )
        state.steps.append(step)
        state.step_counter += 1
        await persistence.upsert_step(principal, step)

        state.consent_prompted = True
        state.final_status = "waiting_user"

        hooks.emit(state.session_id, StepCompletedEvent(data=step))
        hooks.emit(state.session_id, ConsentRequestedEvent(data=consent))
        hooks.emit(state.session_id, AssistantMessageEvent(data=reply))
        hooks.emit(
            state.session_id,
            RunWaitingEvent(
                data=RunWaitingData(
                    run_id=state.run_id,
                    waiting_for="user",
                    detail="Waiting for agency consent decision",
                )
            ),
        )

    state.route = "continue"
    return state
