"""Conversation manager: single composition and verified send path for every assistant message.

Replies are composed deterministically from structured CaseFile data via small templates per
situation, optionally prefixed by a fact-free opening sentence from `converse.compose`. Every
outgoing message passes through `verifier.verify` inside `say()` before persistence or emission.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from opsdesk.agent import documents, persistence, verifier
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.events import AssistantMessageEvent, StepCompletedEvent
from opsdesk.agent.nodes import NodeHooks, deterministic_id, format_inr
from opsdesk.agent.schemas import AgentMessage, AgentStep, CaseIssue, LedgerOperation, LedgerQuote, Stage
from opsdesk.ai.public import (
    ChatMessage,
    MissingFixtureError,
    ModelRequest,
    RequestMetadata,
    get_gateway,
)
from opsdesk.core.errors import ProblemError
from opsdesk.core.money import Money
from opsdesk.core.time import now

ReplyKind = Literal[
    "consent_ask",
    "requote",
    "cancelled_verified",
    "declined",
    "waiver_requested",
    "waiver_declined",
    "approval_waiting",
    "approval_rejected",
    "refund_status",
    "reconfirmation",
    "invoice_request",
    "clarify",
    "handoff",
    "nothing_found",
    "model_failure",
    "consent_remind",
]

_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "converse_compose.md"
_AI_MENTION_RE = re.compile(r"\b(?:AI|artificial intelligence|language model|LLM|chatbot)\b", re.IGNORECASE)


@lru_cache(maxsize=1)
def _load_compose_prompt() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8").strip()


class ReplyPart(BaseModel):
    """Structured input for one situation or issue line in a composed reply."""

    kind: ReplyKind
    issue_id: str | None = None
    ordinal: int | None = None
    data: dict[str, Any] = Field(default_factory=dict)


def _issue_ordinal(state: CaseFile, part: ReplyPart) -> int:
    if part.ordinal is not None:
        return part.ordinal
    issue = state.get_issue(part.issue_id)
    return issue.ordinal if issue is not None else 1


def _render_consent_ask(state: CaseFile, part: ReplyPart, *, numbered: bool) -> str:
    issue = state.get_issue(part.issue_id) or state.actionable_issue()
    ref = (
        str(part.data.get("booking_ref") or "")
        or (state.booking_ref_by_issue.get(issue.id, "") if issue else "")
        or (state.actionable_booking_ref() or "")
    )
    booking = state.bookings.get(ref)
    op = state.operations[-1] if state.operations else None
    quote: LedgerQuote | None = op.quote if op is not None else None
    if booking is None or quote is None:
        return "Please review and approve or decline the consent card to proceed."

    charge_text = format_inr(quote.breakdown.charge)
    refund_text = format_inr(quote.breakdown.refund)
    travellers = ", ".join(booking.travellers)
    extra_cond = (quote.conditions_text or "").strip()
    cond_suffix = f" Conditions: {extra_cond}" if extra_cond and not extra_cond.startswith("Policy tier:") else ""

    if op is not None and op.type in _AMENDMENTS:
        offer = _amendment_offer(op, ref, f" ({booking.hotel}, {booking.city})")
        prefix = f"{_issue_ordinal(state, part)}. " if numbered else ""
        return f"{prefix}{offer} Please review and approve or decline the consent card to proceed."

    if op is not None and op.type == "change_dates":
        if numbered:
            ordinal = _issue_ordinal(state, part)
            return (
                f"{ordinal}. Booking {ref} ({booking.hotel}, {booking.city}; "
                f"travellers: {travellers}): date change ({quote.policy_tier_label}) — "
                f"charge {charge_text}.{cond_suffix} "
                "Please review and approve or decline the consent card to proceed."
            )
        return (
            f"Booking {ref} ({booking.hotel}, {booking.city}; travellers: {travellers}) "
            f"can be amended under '{quote.policy_tier_label}' with a charge of {charge_text}.{cond_suffix} "
            "Please review and approve or decline the consent card to proceed."
        )

    alt_suffix = ""
    if issue is not None:
        other_opts = [o for o in state.options_by_issue.get(issue.id, []) if o.rank > 1]
        if other_opts:
            alt_titles = "; ".join(o.title for o in other_opts)
            alt_suffix = f" Other options available: {alt_titles}."

    doc_notes = documents.disclosure_notes_for_issue(state, issue.id if issue is not None else None)
    doc_suffix = f" {' '.join(doc_notes)}" if doc_notes else ""

    if numbered:
        ordinal = _issue_ordinal(state, part)
        return (
            f"{ordinal}. Booking {ref} ({booking.hotel}, {booking.city}; "
            f"travellers: {travellers}): '{quote.policy_tier_label}' cancellation tier — "
            f"charge {charge_text}, refund {refund_text}.{cond_suffix}{alt_suffix}{doc_suffix} "
            "Please review and approve or decline the consent card to proceed."
        )
    return (
        f"Booking {ref} ({booking.hotel}, {booking.city}; travellers: {travellers}) is in the "
        f"'{quote.policy_tier_label}' cancellation tier. "
        f"Cancelling now incurs a charge of {charge_text} and refunds {refund_text}."
        f"{cond_suffix}{alt_suffix}{doc_suffix} "
        "Please review and approve or decline the consent card to proceed."
    )


_AMENDMENTS = frozenset({"name_correction", "change_room", "issue_credit"})
_OP_NOUNS = {
    "change_dates": "date change",
    "name_correction": "name correction",
    "change_room": "room change",
    "issue_credit": "agency credit",
}


def op_noun(op: LedgerOperation | None) -> str:
    """What the agency asked for, in words: cancellation unless the operation says otherwise."""
    return _OP_NOUNS.get(op.type, "cancellation") if op is not None else "cancellation"


def _amendment_offer(op: LedgerOperation, ref: str, place: str) -> str:
    quote = op.quote
    charge = format_inr(quote.breakdown.charge)
    if op.type == "name_correction":
        return (
            f"For booking {ref}{place} I can correct {quote.params.get('traveller')} to "
            f"{quote.params.get('new_name')}: charge {charge}."
        )
    if op.type == "change_room":
        return (
            f"I can change the room on booking {ref}{place} to {quote.params.get('room_type')} "
            f"({quote.policy_tier_label}): charge {charge}."
        )
    return f"I can issue an agency credit of {format_inr(quote.breakdown.refund)} against booking {ref}{place}."


def _amendment_done(op: LedgerOperation, ref: str, place: str) -> str:
    ext = op.external_ref or ""
    if op.type == "name_correction":
        return (
            f"The traveller name on booking {ref}{place} is corrected to {op.quote.params.get('new_name')} "
            f"and verified (completed).{f' Supplier confirmation: {ext}.' if ext else ''}"
        )
    if op.type == "change_room":
        return (
            f"The room on booking {ref}{place} is changed to {op.quote.params.get('room_type')} and verified "
            f"(completed).{f' Supplier confirmation: {ext}.' if ext else ''} "
            f"Charge: {format_inr(op.quote.breakdown.charge)}."
        )
    return (
        f"The agency credit of {format_inr(op.quote.breakdown.refund)} on booking {ref}{place} is issued and "
        f"verified (completed).{f' Credit reference: {ext}.' if ext else ''}"
    )


def _render_requote(state: CaseFile, part: ReplyPart) -> str:
    ref = str(part.data.get("booking_ref") or state.actionable_booking_ref() or "")
    booking = state.bookings.get(ref)
    op = state.operations[-1] if state.operations else None
    is_date_change = op is not None and op.type == "change_dates"
    no_refund = op is not None and op.type in ("change_dates", "name_correction", "change_room")
    noun = op_noun(op)
    if booking is None or op is None:
        return f"A fresh {noun} quote has been prepared. Please review the updated consent card to proceed."

    prior_quote = state.prior_quote
    new_quote = op.quote
    requote_reason = str(part.data.get("requote_reason") or state.requote_reason or "")
    new_charge = format_inr(new_quote.breakdown.charge)
    new_refund = format_inr(new_quote.breakdown.refund)
    refund_part = "" if no_refund else f" (refund {new_refund})"

    if requote_reason == "waiver_declined":
        return (
            f"The supplier declined the waiver request for booking {ref} ({booking.hotel}, {booking.city}), "
            "so the fee-waived cancellation option is not available. No cancellation has been executed yet. "
            f"The standard '{new_quote.policy_tier_label}' cancellation quote is {new_charge}{refund_part}. "
            "Please review and approve or decline the updated consent card if you would like to proceed."
        )

    if requote_reason == "max_charge_exceeded":
        return (
            f"The current {noun} charge of {new_charge}{refund_part} for booking {ref} "
            f"({booking.hotel}, {booking.city}) exceeds your maximum charge condition, so no {noun} "
            "has been executed yet. Please review and approve or decline the updated consent card if you "
            "would like to proceed at this charge."
        )

    if prior_quote is not None:
        old_charge = format_inr(prior_quote.breakdown.charge)
        if requote_reason == "tier_crossed":
            why = f"the policy tier crossed from '{prior_quote.policy_tier_label}' to '{new_quote.policy_tier_label}'"
        elif requote_reason in ("waiver_decided", "waiver_approved"):
            why = "the supplier approved the waiver request"
        else:
            why = "the previous quote expired"
        return (
            f"The previous {noun} quote for booking {ref} ({booking.hotel}, {booking.city}) is no longer valid "
            f"because {why}. The {noun} charge changed from {old_charge} to {new_charge}"
            f"{refund_part}. No {noun} has been executed yet. "
            "Please review and approve or decline the updated consent card to proceed."
        )
    if op.type in _AMENDMENTS:
        amount_part = f"credit {new_refund}" if op.type == "issue_credit" else f"charge {new_charge}"
        return (
            f"A fresh {noun} quote has been prepared for booking {ref} ({booking.hotel}, {booking.city}): "
            f"{amount_part}. Please review and approve or decline the updated consent card to proceed."
        )
    if is_date_change:
        return (
            f"A fresh date change quote has been prepared for booking {ref} ({booking.hotel}, {booking.city}) "
            f"({new_quote.policy_tier_label}): charge {new_charge}. "
            "Please review and approve or decline the updated consent card to proceed."
        )
    return (
        f"A fresh cancellation quote has been prepared for booking {ref} ({booking.hotel}, {booking.city}) under the "
        f"'{new_quote.policy_tier_label}' tier: charge {new_charge}, refund {new_refund}. "
        "Please review and approve or decline the updated consent card to proceed."
    )


def _render_cancelled_verified(state: CaseFile, part: ReplyPart) -> str:
    op = state.operations[-1] if state.operations else None
    ref = str(part.data.get("booking_ref") or (op.booking_ref if op else ""))
    booking = state.bookings.get(ref)
    hotel_part = f" ({booking.hotel}, {booking.city})" if booking else ""
    if op is None:
        return f"Cancellation completed and verified for booking {ref}{hotel_part}."

    charge_text = format_inr(op.quote.breakdown.charge)
    refund_text = format_inr(op.quote.breakdown.refund)
    refund_ref = f" (refund reference {op.refund_ref})" if op.refund_ref else ""
    ext_ref = op.external_ref or ""
    ext_part = f" Supplier confirmation: {ext_ref}." if ext_ref else ""
    if op.type in _AMENDMENTS:
        return _amendment_done(op, ref, hotel_part)
    if op.type == "change_dates":
        return (
            f"Date change for booking {ref}{hotel_part} is confirmed and verified (completed).{ext_part} "
            f"Amendment charge: {charge_text}."
        )
    return (
        f"Booking {ref}{hotel_part} is cancelled and verified (completed).{ext_part} "
        f"Cancellation charge: {charge_text}; refund due: {refund_text}{refund_ref}."
    )


def _render_declined(state: CaseFile, part: ReplyPart) -> str:
    op = state.operations[-1] if state.operations else None
    ref = str(part.data.get("booking_ref") or (op.booking_ref if op else ""))
    booking = state.bookings.get(ref)
    hotel = f" ({booking.hotel})" if booking else ""
    req_label = op_noun(op)
    return f"Understood — no changes were made to booking {ref}{hotel}. The {req_label} request has been withdrawn."


def _render_waiver_requested(state: CaseFile, part: ReplyPart) -> str:
    ref = str(part.data.get("booking_ref") or state.actionable_booking_ref() or "")
    booking = state.bookings.get(ref)
    hotel_part = f" ({booking.hotel}, {booking.city})" if booking else ""
    waiver_ref = str(part.data.get("waiver_ref") or state.pending_waiver_ref or "").strip()
    ref_suffix = f" ({waiver_ref})" if waiver_ref else ""
    return (
        f"I have submitted a force-majeure waiver request{ref_suffix} to the supplier for booking {ref}{hotel_part}. "
        "No cancellation has been executed yet; I will update you and proceed as soon as the supplier responds."
    )


def _render_waiver_declined(state: CaseFile, part: ReplyPart) -> str:
    ref = str(part.data.get("booking_ref") or state.actionable_booking_ref() or "")
    booking = state.bookings.get(ref)
    hotel_part = f" ({booking.hotel}, {booking.city})" if booking else ""
    return f"The supplier declined the waiver request for booking {ref}{hotel_part}. No cancellation has been executed."


def _render_approval_waiting(state: CaseFile, part: ReplyPart) -> str:
    ref = str(part.data.get("booking_ref") or state.actionable_booking_ref() or "")
    booking = state.bookings.get(ref)
    hotel_part = f" ({booking.hotel}, {booking.city})" if booking else ""
    return (
        f"This operation for booking {ref}{hotel_part} requires internal approval before execution. "
        "No changes have been finalised yet; I will update you once the approval is decided."
    )


def _render_approval_rejected(state: CaseFile, part: ReplyPart) -> str:
    ref = str(part.data.get("booking_ref") or state.actionable_booking_ref() or "")
    booking = state.bookings.get(ref)
    hotel_part = f" ({booking.hotel}, {booking.city})" if booking else ""
    return (
        f"The internal approval request for booking {ref}{hotel_part} was rejected. "
        "No changes were made to the booking."
    )


def _render_refund_status(state: CaseFile, part: ReplyPart, *, numbered: bool) -> str:
    issue = state.get_issue(part.issue_id)
    issue_id = issue.id if issue is not None else (part.issue_id or "")
    ref = state.booking_ref_by_issue.get(issue_id, "")
    refunds = state.refund_results.get(issue_id, {}).get("refunds", [])
    prefix = f"{_issue_ordinal(state, part)}. " if numbered else ""
    if not refunds:
        return f"{prefix}No refund record was found for booking {ref}."
    rf = refunds[0]
    rf_ref = str(rf.get("ref", ""))
    rf_status = str(rf.get("status", "processing"))
    age_days = int(rf.get("age_days", 0))
    sla_days = int(state.policy_rules.get("refund.sla.days", 7))
    remaining = max(0, sla_days - age_days)
    raw_amount = rf.get("amount") or {}
    amount = Money(
        amount_minor=int(raw_amount.get("amount_minor", 0)),
        currency=str(raw_amount.get("currency", "INR")),
    )
    if rf_status == "settled":
        return f"{prefix}Refund {rf_ref} for booking {ref} ({format_inr(amount)}) is settled."
    return (
        f"{prefix}Refund {rf_ref} for booking {ref} ({format_inr(amount)}) is {rf_status} "
        f"({age_days} days elapsed against the {sla_days}-day SLA; expected within {remaining} days)."
    )


def _render_reconfirmation(state: CaseFile, part: ReplyPart, *, numbered: bool) -> str:
    issue = state.get_issue(part.issue_id)
    issue_id = issue.id if issue is not None else (part.issue_id or "")
    ref = state.booking_ref_by_issue.get(issue_id, "")
    booking = state.bookings.get(ref)
    reconf = state.reconfirm_results.get(issue_id, {})
    conf_no = str(reconf.get("hotel_confirmation_no", ""))
    hotel = booking.hotel if booking else str(reconf.get("hotel", ""))
    city = f", {booking.city}" if booking else ""
    prefix = f"{_issue_ordinal(state, part)}. " if numbered else ""
    return f"{prefix}Booking {ref} ({hotel}{city}) is confirmed — hotel confirmation number {conf_no}."


def _render_invoice_request(state: CaseFile, part: ReplyPart, *, numbered: bool) -> str:
    issue = state.get_issue(part.issue_id)
    issue_id = issue.id if issue is not None else (part.issue_id or "")
    ref = state.booking_ref_by_issue.get(issue_id, "")
    booking = state.bookings.get(ref)
    prefix = f"{_issue_ordinal(state, part)}. " if numbered else ""
    if booking is None:
        return f"{prefix}Your GST tax invoice request for booking {ref} has been logged for our accounts team."
    return (
        f"{prefix}Your GST tax invoice request for booking {ref} ({booking.hotel}, {booking.city}) "
        "has been logged with the booking details for our accounts team."
    )


def _render_clarify(state: CaseFile, part: ReplyPart) -> str:
    mode = str(part.data.get("mode") or state.clarify_mode)
    issue_id = part.issue_id or state.clarify_issue_id or ""
    if mode == "disambiguate":
        candidates = state.candidates_by_issue.get(issue_id, [])
        if candidates:
            lines = [
                f"- {b.ref}: {b.hotel}, {b.city} (travellers: {', '.join(b.travellers)}; "
                f"check-in {b.check_in.date().isoformat()})"
                for b in candidates
            ]
            return "I found multiple matching bookings. Which booking would you like to proceed with?\n" + "\n".join(
                lines
            )
    if mode == "missing_detail":
        ref = state.booking_ref_by_issue.get(issue_id, "")
        ref_part = f" for booking {ref}" if ref else ""
        asked = state.get_issue(issue_id)
        if asked is not None and asked.intent_code == "amendment_name":
            return f"What is the correct spelling of the traveller's name{ref_part}, as it appears on their ID?"
        return f"Which room category or bed type would you like to request{ref_part}?"
    return (
        "Which booking would you like me to help with? "
        "Please share the booking reference, traveller name, or hotel and city."
    )


def _render_handoff_issue_line(state: CaseFile, issue: CaseIssue, *, numbered: bool, reason_override: str = "") -> str:
    ref = state.booking_ref_by_issue.get(issue.id)
    booking = state.bookings.get(ref) if ref else None
    prefix = f"{issue.ordinal}. " if numbered else ""

    refunds = state.refund_results.get(issue.id, {}).get("refunds", [])
    if issue.intent_code == "refund_status" and refunds:
        rf = refunds[0]
        rf_ref = str(rf.get("ref", ""))
        rf_status = str(rf.get("status", "pending"))
        age_days = int(rf.get("age_days", 0))
        sla_days = int(state.policy_rules.get("refund.sla.days", 7))
        raw_amount = rf.get("amount") or {}
        amount = Money(
            amount_minor=int(raw_amount.get("amount_minor", 0)),
            currency=str(raw_amount.get("currency", "INR")),
        )
        ref_part = f" for booking {ref}" if ref else ""
        return (
            f"{prefix}Refund {rf_ref}{ref_part} ({format_inr(amount)}) is {rf_status} "
            f"({age_days} days against the {sla_days}-day target); handed off to our operations desk."
        )

    if numbered:
        if ref and booking:
            header = f"Booking {ref} ({booking.hotel}, {booking.city})"
        elif ref:
            header = f"Booking {ref}"
        else:
            header = issue.summary
        reason = reason_override or state.handoff_reasons_by_issue.get(issue.id)
        if reason:
            return f"{prefix}{header}: {reason} Passed to a colleague on our operations desk to follow up."
        label = issue.intent_code.replace("_", " ")
        return f"{prefix}{header} ({label}): Passed to a colleague on our operations desk to follow up."

    reason = reason_override or state.handoff_reasons_by_issue.get(issue.id) or state.handoff_reason or ""
    return f"{reason} I have passed the details to a colleague on our operations desk to follow up.".strip()


def _render_handoff(state: CaseFile, part: ReplyPart, *, numbered: bool) -> str:
    issue = state.get_issue(part.issue_id)
    reason_override = str(part.data.get("reason") or "")
    if issue is not None:
        return _render_handoff_issue_line(state, issue, numbered=numbered, reason_override=reason_override)

    reason = reason_override or state.handoff_reason or "This request needs an operations specialist."
    return f"{reason} I have passed the details to a colleague on our operations desk to follow up."


def _render_nothing_found(part: ReplyPart) -> str:
    detail = str(part.data.get("reason") or "").strip()
    if detail:
        return f"{detail} Please double-check the booking reference or share the traveller name and city."
    return (
        "I could not find a matching booking for your request. "
        "Please share the booking reference or traveller name and city."
    )


def _render_model_failure(state: CaseFile, part: ReplyPart) -> str:
    return (
        "I could not process this request automatically right now. "
        "I have passed the details to a colleague on our operations desk to follow up."
    )


def _render_consent_remind(state: CaseFile) -> str:
    pending = [c for c in state.consent_requests if c.state == "pending"]
    if len(pending) == 1:
        cr = pending[0]
        ref = state.actionable_booking_ref() or ""
        op = next((o for o in state.operations if o.id == cr.operation_id), None)
        noun = op_noun(op)
        amount_part = (
            f"credit {format_inr(op.quote.breakdown.refund)}"
            if op is not None and op.type == "issue_credit"
            else f"charge {format_inr(cr.charge)}"
        )
        ref_part = f" for booking {ref}" if ref else ""
        return (
            "I didn't record a consent decision from that message. "
            f"Please use the consent card to approve or decline the {noun}{ref_part} "
            f"({amount_part}), or reply clearly with 'yes' or 'no'."
        )
    return (
        "I didn't record a consent decision from that message. "
        "Please use the consent card to approve or decline each pending request."
    )


def compose(state: CaseFile, parts: Sequence[ReplyPart]) -> str:
    """Render a deterministic reply from structured CaseFile values using per-situation templates."""
    if not parts:
        return ""
    numbered = len(parts) > 1
    ordered = sorted(parts, key=lambda p: _issue_ordinal(state, p)) if numbered else list(parts)
    lines: list[str] = []
    for part in ordered:
        if part.kind == "consent_ask":
            lines.append(_render_consent_ask(state, part, numbered=numbered))
        elif part.kind == "requote":
            lines.append(_render_requote(state, part))
        elif part.kind == "cancelled_verified":
            lines.append(_render_cancelled_verified(state, part))
        elif part.kind == "declined":
            lines.append(_render_declined(state, part))
        elif part.kind == "waiver_requested":
            lines.append(_render_waiver_requested(state, part))
        elif part.kind == "waiver_declined":
            lines.append(_render_waiver_declined(state, part))
        elif part.kind == "approval_waiting":
            lines.append(_render_approval_waiting(state, part))
        elif part.kind == "approval_rejected":
            lines.append(_render_approval_rejected(state, part))
        elif part.kind == "refund_status":
            lines.append(_render_refund_status(state, part, numbered=numbered))
        elif part.kind == "reconfirmation":
            lines.append(_render_reconfirmation(state, part, numbered=numbered))
        elif part.kind == "invoice_request":
            lines.append(_render_invoice_request(state, part, numbered=numbered))
        elif part.kind == "clarify":
            lines.append(_render_clarify(state, part))
        elif part.kind == "handoff":
            lines.append(_render_handoff(state, part, numbered=numbered))
        elif part.kind == "nothing_found":
            lines.append(_render_nothing_found(part))
        elif part.kind == "model_failure":
            lines.append(_render_model_failure(state, part))
        elif part.kind == "consent_remind":
            lines.append(_render_consent_remind(state))
    return "\n".join(line for line in lines if line)


def _fact_free_compose_input(state: CaseFile, parts: Sequence[ReplyPart]) -> str:
    """Build a strictly fact-free payload for `converse.compose`: only intent codes, outcome kinds, and counts."""
    outcomes: list[dict[str, str]] = []
    for part in parts:
        issue = state.get_issue(part.issue_id)
        outcomes.append(
            {
                "intent": issue.intent_code if issue is not None else "general",
                "outcome": part.kind,
            }
        )
    payload = {"issue_count": len(parts), "outcomes": outcomes}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


async def _record_step(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    step_id: str,
    stage: Stage,
    kind: Literal["llm", "guardrail"],
    name: str,
    summary: str,
    status: Literal["ok", "error", "skipped"],
    cost: Money | None = None,
    latency_ms: int = 0,
) -> AgentStep:
    principal = state.principal.to_principal()
    step = AgentStep(
        id=step_id,
        run_id=state.run_id,
        stage=stage,
        kind=kind,
        name=name,
        summary=summary,
        status=status,
        cost=cost or Money.zero(),
        latency_ms=latency_ms,
        at=now(),
    )
    state.steps.append(step)
    state.step_counter += 1
    await persistence.upsert_step(principal, step)
    hooks.emit(state.session_id, StepCompletedEvent(data=step))
    return step


async def compose_with_prose(
    state: CaseFile,
    hooks: NodeHooks,
    parts: Sequence[ReplyPart],
    *,
    stage: Stage,
    key: str | tuple[str, ...],
) -> tuple[str, str]:
    """Compose a reply with an optional fact-free opening sentence from `converse.compose`.

    Returns `(composed_text, template_only_text)`. If `converse.compose` has no fixture in scripted
    mode or fails, records a `skipped` step and returns `(template_only_text, template_only_text)`.
    """
    template_text = compose(state, parts)
    if not template_text:
        return "", ""

    key_parts = (key,) if isinstance(key, str) else key
    step_id = deterministic_id("stp", state.run_id, "converse_compose", *key_parts)
    started = time.perf_counter()

    if state.budget.exceeded:
        await _record_step(
            state,
            hooks,
            step_id=step_id,
            stage=stage,
            kind="llm",
            name="converse.compose",
            summary="converse.compose: skipped (budget exceeded)",
            status="skipped",
            latency_ms=0,
        )
        return template_text, template_text

    req = ModelRequest(
        purpose="converse.compose",
        tier="fast",
        system=_load_compose_prompt(),
        messages=[ChatMessage(role="user", content=_fact_free_compose_input(state, parts))],
        max_tokens=80,
        temperature=0.0,
        metadata=RequestMetadata(
            run_id=state.run_id,
            step_id=step_id,
            agency_id=state.principal.agency_id,
            module="agent",
        ),
    )

    try:
        resp = await get_gateway().complete(req)
    except MissingFixtureError:
        await _record_step(
            state,
            hooks,
            step_id=step_id,
            stage=stage,
            kind="llm",
            name="converse.compose",
            summary="converse.compose: skipped (no fixture)",
            status="skipped",
            latency_ms=round((time.perf_counter() - started) * 1000),
        )
        return template_text, template_text
    except (ProblemError, Exception):
        await _record_step(
            state,
            hooks,
            step_id=step_id,
            stage=stage,
            kind="llm",
            name="converse.compose",
            summary="converse.compose: skipped (unavailable)",
            status="skipped",
            latency_ms=round((time.perf_counter() - started) * 1000),
        )
        return template_text, template_text

    state.budget.spent_minor += resp.cost.amount_minor
    opening = " ".join((resp.text or "").split())
    if opening and _AI_MENTION_RE.search(opening):
        await _record_step(
            state,
            hooks,
            step_id=step_id,
            stage=stage,
            kind="llm",
            name="converse.compose",
            summary="converse.compose: skipped (disallowed AI mention)",
            status="skipped",
            cost=resp.cost,
            latency_ms=resp.latency_ms or round((time.perf_counter() - started) * 1000),
        )
        return template_text, template_text
    await _record_step(
        state,
        hooks,
        step_id=step_id,
        stage=stage,
        kind="llm",
        name="converse.compose",
        summary="converse.compose: composed opening sentence" if opening else "converse.compose: empty opening",
        status="ok",
        cost=resp.cost,
        latency_ms=resp.latency_ms or round((time.perf_counter() - started) * 1000),
    )
    if not opening:
        return template_text, template_text
    return f"{opening}\n{template_text}", template_text


async def say(
    state: CaseFile,
    hooks: NodeHooks,
    text: str,
    *,
    key: str | tuple[str, ...],
    template_fallback: str | None = None,
    stage: Stage | None = None,
    is_question: bool = False,
) -> AgentMessage | None:
    """Verify, persist, and emit an assistant message. Single send path for all nodes.

    - Enforces one open question at a time when `is_question=True`.
    - Runs `verifier.verify` before sending and records a `guardrail` AgentStep.
    - If verification fails and `template_fallback` differs from `text`, retries once with
      `template_fallback` (dropping optional prose).
    - If verification still fails, does NOT send anything and routes the run to `handoff`.
    """
    if is_question and state.open_questions:
        return None

    principal = state.principal.to_principal()
    active_stage: Stage = stage or state.stage
    key_parts = (key,) if isinstance(key, str) else key
    started = time.perf_counter()

    result = verifier.verify(state, text)
    if result.ok:
        await _record_step(
            state,
            hooks,
            step_id=deterministic_id("stp", state.run_id, "claim_verifier", *key_parts),
            stage=active_stage,
            kind="guardrail",
            name="claim_verifier",
            summary="claim_verifier: ok",
            status="ok",
            latency_ms=round((time.perf_counter() - started) * 1000),
        )
        final_text = text
    else:
        await _record_step(
            state,
            hooks,
            step_id=deterministic_id("stp", state.run_id, "claim_verifier", *key_parts, "initial"),
            stage=active_stage,
            kind="guardrail",
            name="claim_verifier",
            summary=f"claim_verifier: rejected: {', '.join(result.unsupported)}",
            status="error",
            latency_ms=round((time.perf_counter() - started) * 1000),
        )
        final_text = ""
        if template_fallback is not None and template_fallback != text:
            fb_started = time.perf_counter()
            fb_result = verifier.verify(state, template_fallback)
            if fb_result.ok:
                await _record_step(
                    state,
                    hooks,
                    step_id=deterministic_id("stp", state.run_id, "claim_verifier", *key_parts, "fallback"),
                    stage=active_stage,
                    kind="guardrail",
                    name="claim_verifier",
                    summary="claim_verifier: ok (template fallback)",
                    status="ok",
                    latency_ms=round((time.perf_counter() - fb_started) * 1000),
                )
                final_text = template_fallback
            else:
                await _record_step(
                    state,
                    hooks,
                    step_id=deterministic_id("stp", state.run_id, "claim_verifier", *key_parts, "fallback"),
                    stage=active_stage,
                    kind="guardrail",
                    name="claim_verifier",
                    summary=f"claim_verifier: rejected: {', '.join(fb_result.unsupported)}",
                    status="error",
                    latency_ms=round((time.perf_counter() - fb_started) * 1000),
                )
                bad_tokens = fb_result.unsupported
        else:
            bad_tokens = result.unsupported

        if not final_text:
            state.route = "handoff"
            state.final_status = "handed_off"
            state.verification_failed = True
            state.handoff_reason = f"Reply verification failed: unsupported claim(s): {', '.join(bad_tokens)}."
            return None

    reply = AgentMessage(
        id=deterministic_id("amsg", state.run_id, *key_parts),
        session_id=state.session_id,
        role="assistant",
        content=final_text,
        created_at=now(),
        run_id=state.run_id,
    )
    state.messages.append(reply)
    await persistence.add_message(principal, reply)
    hooks.emit(state.session_id, AssistantMessageEvent(data=reply))
    return reply
