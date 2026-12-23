"""Reasoner: deterministic option generators, `reason.rank` model ranking, and `explicit_request_first` guardrail."""

from __future__ import annotations

import json
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from opsdesk.agent import documents, persistence, verifier
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.events import StepCompletedEvent
from opsdesk.agent.nodes import NodeHooks, deterministic_id, format_inr
from opsdesk.agent.schemas import AgentStep, CaseIssue, LedgerQuote, ResolutionOption
from opsdesk.agent.standins import FindAlternativesOutput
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

_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "reason_rank.md"
_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_AI_MENTION_RE = re.compile(r"\b(?:AI|artificial intelligence|language model|LLM|chatbot)\b", re.IGNORECASE)


@lru_cache(maxsize=1)
def _load_reason_rank_prompt() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8").strip()


class ReasonRankOutput(BaseModel):
    """Structured output for purpose `reason.rank`."""

    ranked_ids: list[str] = Field(default_factory=list)
    recommended_id: str | None = None
    notes: dict[str, str] = Field(default_factory=dict)


def enforce_requested_cancellation_first(
    issue: CaseIssue,
    options: list[ResolutionOption],
    quote: LedgerQuote | None = None,
) -> list[ResolutionOption]:
    """Guardrail `cancellation.explicit_request_first`:
    When the explicit request is a cancellation, rank 1 must be that cancellation with its exact quote.
    """
    if issue.explicit_request not in ("cancel_booking", "cancel_item"):
        return sorted(options, key=lambda o: o.rank)

    requested = [o for o in options if o.kind == "cancel" and o.is_requested_action and not o.is_retention_offer]
    if not requested:
        raise ProblemError(
            "policy_violation",
            detail="Explicit cancellation request must include the requested cancellation option.",
        )

    primary = sorted(requested, key=lambda o: o.rank)[0]
    if quote is not None:
        if primary.charge is None or primary.charge.amount_minor != quote.breakdown.charge.amount_minor:
            raise ProblemError(
                "policy_violation",
                detail="Requested cancellation option charge must match the ledger quote exactly.",
            )

    others = [o for o in sorted(options, key=lambda o: o.rank) if o.id != primary.id]
    ordered = [primary, *others]
    return [opt.model_copy(update={"rank": idx + 1}) for idx, opt in enumerate(ordered)]


async def apply_explicit_request_first_guardrail(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    issue: CaseIssue,
    options: list[ResolutionOption],
    quote: LedgerQuote | None = None,
) -> list[ResolutionOption]:
    """Enforce `cancellation.explicit_request_first` and record a guardrail step in trace."""
    started = time.perf_counter()
    before_first_id = options[0].id if options else None
    validated = enforce_requested_cancellation_first(issue, options, quote=quote)
    reordered = before_first_id is not None and bool(validated) and validated[0].id != before_first_id

    if issue.explicit_request in ("cancel_booking", "cancel_item"):
        principal = state.principal.to_principal()
        charge_text = format_inr(validated[0].charge) if validated and validated[0].charge is not None else "₹0"
        summary = (
            f"cancellation.explicit_request_first: reordered requested cancellation to rank 1 ({charge_text})"
            if reordered
            else f"cancellation.explicit_request_first: verified requested cancellation at rank 1 ({charge_text})"
        )
        step_suffix = f"r{state.requote_round}" if state.requote_round > 0 else "r0"
        step = AgentStep(
            id=deterministic_id("stp", state.run_id, "guardrail", "explicit_request_first", issue.id, step_suffix),
            run_id=state.run_id,
            stage="reason",
            kind="guardrail",
            name="cancellation.explicit_request_first",
            summary=summary,
            status="ok",
            cost=Money.zero(),
            latency_ms=round((time.perf_counter() - started) * 1000),
            at=now(),
        )
        state.steps.append(step)
        state.step_counter += 1
        await persistence.upsert_step(principal, step)
        hooks.emit(state.session_id, StepCompletedEvent(data=step))

    return validated


def _rule_is_eligible(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, dict):
        return bool(value.get("eligible", False))
    return False


def waiver_rule_eligible(state: CaseFile) -> bool:
    return _rule_is_eligible(state.policy_rules.get("waiver.force_majeure.airspace"))


def retention_date_change_eligible(state: CaseFile) -> bool:
    return _rule_is_eligible(state.policy_rules.get("retention.date_change.same_rate"))


def extract_disruption_evidence(state: CaseFile) -> tuple[bool, str | None, str | None]:
    """Check corroborated flight disruption or travel advisory evidence in the CaseFile.

    Returns `(has_evidence, rebooking_date_iso, summary_label)`.
    """
    evidence_parts: list[str] = []
    rebooking_date: str | None = None

    for flight in state.flight_statuses.values():
        status = str(flight.get("status", "")).lower()
        if status in ("cancelled", "diverted"):
            carrier = str(flight.get("carrier", "")).strip()
            number = str(flight.get("number", "")).strip()
            reason = str(flight.get("reason") or "").strip()
            label = f"flight {carrier} {number} {status}" + (f" ({reason})" if reason else "")
            evidence_parts.append(label)
        if rebooking_date is None:
            for opt_text in flight.get("rebooking_options") or []:
                match = _ISO_DATE_RE.search(str(opt_text))
                if match:
                    rebooking_date = match.group(1)
                    break

    for adv in state.advisories:
        severity = str(adv.get("severity", "")).lower()
        if severity in ("critical", "warning"):
            title = str(adv.get("title") or adv.get("id") or "travel advisory").strip()
            evidence_parts.append(title)

    if not evidence_parts:
        return False, rebooking_date, None
    return True, rebooking_date, "; ".join(evidence_parts)


def generate_cancellation_options(
    state: CaseFile,
    *,
    issue: CaseIssue,
    booking_ref: str,
    quote: LedgerQuote,
    alternatives: FindAlternativesOutput | None = None,
) -> list[ResolutionOption]:
    """Deterministic option generator for cancellation requests.

    The model cannot invent options outside what this generator produces.
    """
    has_charge = quote.breakdown.charge.amount_minor > 0
    has_disruption, _rebooking_date, evidence_label = extract_disruption_evidence(state)
    blocked_by_date_mismatch = documents.has_uncorroborated_date_mismatch(state, issue.id)
    can_waive = (
        has_charge
        and waiver_rule_eligible(state)
        and has_disruption
        and not blocked_by_date_mismatch
        and state.waiver_outcome != "declined"
    )

    options: list[ResolutionOption] = [
        ResolutionOption(
            id=deterministic_id("rop", state.run_id, issue.id, "cancel"),
            issue_id=issue.id,
            kind="cancel",
            title=f"Cancel {booking_ref} under policy ({quote.policy_tier_label})",
            explanation=(
                f"Cancels booking {booking_ref} under the {quote.policy_tier_label} tier: "
                f"charge {format_inr(quote.breakdown.charge)}, refund {format_inr(quote.breakdown.refund)}."
            ),
            quote_id=quote.id,
            charge=quote.breakdown.charge,
            is_requested_action=True,
            is_retention_offer=False,
            recommended=not can_waive,
            rank=1,
        )
    ]

    if can_waive:
        savings = format_inr(quote.breakdown.charge)
        evidence_text = f" ({evidence_label})" if evidence_label else ""
        options.append(
            ResolutionOption(
                id=deterministic_id("rop", state.run_id, issue.id, "waiver_then_cancel"),
                issue_id=issue.id,
                kind="waiver_then_cancel",
                title=f"Request force-majeure waiver then cancel {booking_ref} at ₹0",
                explanation=(
                    f"Corroborated disruption evidence{evidence_text} supports requesting a "
                    f"waiver.force_majeure.airspace supplier waiver to cancel {booking_ref} at ₹0 "
                    f"(saving {savings})."
                ),
                quote_id=None,
                charge=Money.zero(),
                is_requested_action=False,
                is_retention_offer=False,
                recommended=True,
                rank=len(options) + 1,
                constraints=["Requires supplier waiver approval before cancellation at ₹0"],
            )
        )

    if (
        has_charge
        and retention_date_change_eligible(state)
        and alternatives is not None
        and alternatives.date_change is not None
        and alternatives.date_change.available
    ):
        dc = alternatives.date_change
        rate_label = (
            "same rate" if dc.same_rate and dc.price_difference.amount_minor == 0 else format_inr(dc.price_difference)
        )
        options.append(
            ResolutionOption(
                id=deterministic_id("rop", state.run_id, issue.id, "amend_dates"),
                issue_id=issue.id,
                kind="amend_dates",
                title=f"Move stay for {booking_ref} to {dc.new_check_in} ({rate_label})",
                explanation=(
                    f"Moves booking {booking_ref} at {dc.hotel} to check-in {dc.new_check_in} "
                    f"({dc.nights} nights, check-out {dc.new_check_out}) with price difference "
                    f"{format_inr(dc.price_difference)}."
                ),
                quote_id=None,
                charge=dc.price_difference,
                is_requested_action=False,
                is_retention_offer=True,
                recommended=False,
                rank=len(options) + 1,
                constraints=["Subject to hotel availability at confirmation"],
            )
        )

    if has_charge and alternatives is not None and alternatives.alternative_hotels:
        for idx, alt_hotel in enumerate(alternatives.alternative_hotels[:2]):
            if not alt_hotel.available:
                continue
            options.append(
                ResolutionOption(
                    id=deterministic_id("rop", state.run_id, issue.id, f"alt_hotel_{idx}"),
                    issue_id=issue.id,
                    kind="alternative_hotel",
                    title=f"Rebook at {alt_hotel.hotel}, {alt_hotel.city} ({format_inr(alt_hotel.price_difference)})",
                    explanation=(
                        f"Alternative property {alt_hotel.hotel} in {alt_hotel.city} with price difference "
                        f"{format_inr(alt_hotel.price_difference)}."
                    ),
                    quote_id=None,
                    charge=alt_hotel.price_difference,
                    is_requested_action=False,
                    is_retention_offer=True,
                    recommended=False,
                    rank=len(options) + 1,
                )
            )

    return options


def generate_amend_dates_options(
    state: CaseFile,
    *,
    issue: CaseIssue,
    booking_ref: str,
    quote: LedgerQuote,
    alternatives: FindAlternativesOutput | None = None,
) -> list[ResolutionOption]:
    """Deterministic option generator for date-change amendment requests."""
    dc = alternatives.date_change if alternatives is not None else None
    if dc is not None and dc.available:
        title = f"Change dates for {booking_ref} to {dc.new_check_in} ({quote.policy_tier_label})"
        explanation = (
            f"Changes booking {booking_ref} at {dc.hotel} to check-in {dc.new_check_in} "
            f"(check-out {dc.new_check_out}, {dc.nights} nights): "
            f"charge {format_inr(quote.breakdown.charge)}."
        )
    else:
        title = f"Change dates for {booking_ref} ({quote.policy_tier_label})"
        explanation = (
            f"Changes booking {booking_ref} dates under {quote.policy_tier_label}: "
            f"charge {format_inr(quote.breakdown.charge)}."
        )

    return [
        ResolutionOption(
            id=deterministic_id("rop", state.run_id, issue.id, "amend_dates"),
            issue_id=issue.id,
            kind="amend_dates",
            title=title,
            explanation=explanation,
            quote_id=quote.id,
            charge=quote.breakdown.charge,
            is_requested_action=True,
            is_retention_offer=False,
            recommended=True,
            rank=1,
        )
    ]


def generate_reconfirm_options(
    state: CaseFile,
    *,
    issue: CaseIssue,
    booking_ref: str,
) -> tuple[list[ResolutionOption], str | None]:
    """Deterministic option generator for supplier reconfirmation requests."""
    reconf = state.reconfirm_results.get(issue.id, {})
    status = reconf.get("status")
    conf_no = reconf.get("hotel_confirmation_no")
    hotel = reconf.get("hotel", "")
    if status == "confirmed" and conf_no:
        opt = ResolutionOption(
            id=deterministic_id("rop", state.run_id, issue.id, "reconfirm"),
            issue_id=issue.id,
            kind="reconfirm",
            title=f"Confirmed: {booking_ref} ({conf_no})",
            explanation=f"Booking {booking_ref} at {hotel} is confirmed with hotel confirmation number {conf_no}.",
            is_requested_action=True,
            is_retention_offer=False,
            recommended=True,
            rank=1,
        )
        return [opt], None
    return [], f"Booking {booking_ref} could not be confirmed automatically (status: {status})."


def generate_refund_options(
    state: CaseFile,
    *,
    issue: CaseIssue,
    booking_ref: str,
    silence_threshold: float,
) -> tuple[list[ResolutionOption], str | None, bool, float]:
    """Deterministic option generator for refund-status requests.

    Returns `(options, handoff_reason, supplier_silent, silent_hours)`.
    """
    refunds = state.refund_results.get(issue.id, {}).get("refunds", [])
    sla_days = int(state.policy_rules.get("refund.sla.days", 7))
    if not refunds:
        return [], f"No refund record found for booking {booking_ref}.", False, 0.0

    rf = refunds[0]
    rf_ref = str(rf.get("ref", ""))
    rf_status = str(rf.get("status", "unknown"))
    age_days = int(rf.get("age_days", 0))
    raw_amount = rf.get("amount") or {}
    amount = Money(
        amount_minor=int(raw_amount.get("amount_minor", 0)),
        currency=str(raw_amount.get("currency", "INR")),
    )
    amount_text = format_inr(amount)

    ctx = state.context.get(issue.id)
    silent_hours = max(
        (
            float(c.get("hours_since_supplier_reply") or 0)
            for c in (ctx.side_conversations if ctx else [])
            if c.get("status") != "closed"
        ),
        default=0.0,
    )
    supplier_silent = silent_hours > silence_threshold
    overdue = rf_status != "settled" and age_days > sla_days
    needs_handoff = overdue or (rf_status != "settled" and supplier_silent) or rf_status == "failed"

    opt = ResolutionOption(
        id=deterministic_id("rop", state.run_id, issue.id, "refund_chase"),
        issue_id=issue.id,
        kind="refund_chase",
        title=f"Refund {rf_ref}: {rf_status} ({age_days} days)",
        explanation=(
            f"Refund {rf_ref} for {booking_ref} ({amount_text}) is {rf_status} at {age_days} days "
            f"against the {sla_days}-day SLA."
        ),
        is_requested_action=True,
        is_retention_offer=False,
        recommended=True,
        rank=1,
    )

    if not needs_handoff:
        return [opt], None, False, silent_hours

    reasons: list[str] = []
    if overdue:
        reasons.append(f"exceeding the {sla_days}-day SLA")
    if supplier_silent:
        reasons.append(f"supplier unresponsive for {silent_hours:g} hours (threshold: {silence_threshold:g} hours)")
    if rf_status == "failed":
        reasons.append("refund failed")
    reason_suffix = ", ".join(reasons)
    handoff_reason = f"Refund {rf_ref} ({amount_text}) is {rf_status} for {age_days} days ({reason_suffix})."
    return [opt], handoff_reason, supplier_silent, silent_hours


# A long bare number in prose is an amount in paise or an id the agency can't read; ours are formatted (₹18,400).
# Amounts a person cannot read: the ledger's minor units named as such, or a figure of five or more digits
# (grouped or not) with no currency in front. "₹18,400" and "INR 18,400" pass; references like
# TBOH-418230 are not figures, because a letter or hyphen precedes them.
_MINOR_UNITS_RE = re.compile(r"\b(?:minor\s+units?|paise)\b", re.IGNORECASE)
_FIGURE_RE = re.compile(r"(?<![\w,.\-₹])\d{1,3}(?:,\d{2,3})+(?![\w,]|\.\d)|(?<![\w,.\-₹])\d{5,}(?![\w,-]|\.\d)")
_CURRENCY_BEFORE_RE = re.compile(r"(?:₹|\bINR|\bRs\.?)\s*$", re.IGNORECASE)


def _has_unreadable_amount(note: str) -> bool:
    if _MINOR_UNITS_RE.search(note):
        return True
    for match in _FIGURE_RE.finditer(note):
        if int(match.group().replace(",", "")) >= 10_000 and not _CURRENCY_BEFORE_RE.search(note[: match.start()]):
            return True
    return False


def _note_is_safe(
    state: CaseFile,
    *,
    issue_id: str,
    candidates: list[ResolutionOption],
    note: str,
) -> bool:
    cleaned = " ".join(note.split()).strip()
    if not cleaned or len(cleaned) > 280:
        return False
    if _AI_MENTION_RE.search(cleaned):
        return False
    if _has_unreadable_amount(cleaned):
        return False
    # Verify any money amounts, dates, or references in the note against CaseFile + candidate option evidence.
    snapshot = state.model_copy(update={"options_by_issue": {**state.options_by_issue, issue_id: candidates}})
    return verifier.verify(snapshot, cleaned).ok


async def rank_options_with_model(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    issue: CaseIssue,
    options: list[ResolutionOption],
) -> list[ResolutionOption]:
    """Call frozen purpose `reason.rank` to rank/explain candidate options produced by deterministic generators.

    - Only invoked when `len(options) > 1`.
    - Ignores any invented option IDs and preserves all deterministic candidates.
    - Falls back gracefully to deterministic ordering on `MissingFixtureError` / `ProblemError`.
    """
    if len(options) <= 1:
        return options

    principal = state.principal.to_principal()
    step_suffix = f"r{state.requote_round}" if state.requote_round > 0 else "r0"
    step_id = deterministic_id("stp", state.run_id, "reason_rank", issue.id, step_suffix)
    started = time.perf_counter()

    if state.budget.exceeded:
        step = AgentStep(
            id=step_id,
            run_id=state.run_id,
            stage="reason",
            kind="llm",
            name="reason.rank",
            summary="reason.rank: skipped (budget exceeded)",
            status="skipped",
            cost=Money.zero(),
            latency_ms=0,
            at=now(),
        )
        state.steps.append(step)
        state.step_counter += 1
        await persistence.upsert_step(principal, step)
        hooks.emit(state.session_id, StepCompletedEvent(data=step))
        return options

    payload = {
        "issue_summary": issue.summary,
        "intent_code": issue.intent_code,
        "explicit_request": issue.explicit_request,
        "candidates": [
            {
                "id": o.id,
                "kind": o.kind,
                "title": o.title,
                "charge_minor": o.charge.amount_minor if o.charge is not None else None,
                "is_requested_action": o.is_requested_action,
                "is_retention_offer": o.is_retention_offer,
                "recommended": o.recommended,
                "rank": o.rank,
            }
            for o in options
        ],
    }

    req = ModelRequest(
        purpose="reason.rank",
        tier="fast",
        system=_load_reason_rank_prompt(),
        messages=[ChatMessage(role="user", content=json.dumps(payload, sort_keys=True, separators=(",", ":")))],
        max_tokens=300,
        temperature=0.0,
        metadata=RequestMetadata(
            run_id=state.run_id,
            step_id=step_id,
            agency_id=state.principal.agency_id,
            module="agent",
        ),
    )

    try:
        parsed = await get_gateway().structured(req, ReasonRankOutput)
    except MissingFixtureError:
        step = AgentStep(
            id=step_id,
            run_id=state.run_id,
            stage="reason",
            kind="llm",
            name="reason.rank",
            summary="reason.rank: skipped (no fixture)",
            status="skipped",
            cost=Money.zero(),
            latency_ms=round((time.perf_counter() - started) * 1000),
            at=now(),
        )
        state.steps.append(step)
        state.step_counter += 1
        await persistence.upsert_step(principal, step)
        hooks.emit(state.session_id, StepCompletedEvent(data=step))
        return options
    except (ProblemError, Exception) as exc:
        budget_hit = isinstance(exc, ProblemError) and exc.code == "budget_exceeded"
        if budget_hit:
            state.budget.spent_minor = max(state.budget.spent_minor, state.budget.limit_minor + 1)
        step = AgentStep(
            id=step_id,
            run_id=state.run_id,
            stage="reason",
            kind="llm",
            name="reason.rank",
            summary="reason.rank: exceeded run budget" if budget_hit else "reason.rank: skipped (unavailable)",
            status="error" if budget_hit else "skipped",
            cost=Money.zero(),
            latency_ms=round((time.perf_counter() - started) * 1000),
            at=now(),
        )
        state.steps.append(step)
        state.step_counter += 1
        await persistence.upsert_step(principal, step)
        hooks.emit(state.session_id, StepCompletedEvent(data=step))
        return options

    by_id = {o.id: o for o in options}
    ordered_ids: list[str] = []
    ignored_ids: list[str] = []
    for cand_id in parsed.ranked_ids:
        if cand_id in by_id and cand_id not in ordered_ids:
            ordered_ids.append(cand_id)
        elif cand_id not in by_id:
            ignored_ids.append(cand_id)
    for o in options:
        if o.id not in ordered_ids:
            ordered_ids.append(o.id)

    rec_id = parsed.recommended_id if parsed.recommended_id in by_id else None

    ranked: list[ResolutionOption] = []
    for idx, opt_id in enumerate(ordered_ids, start=1):
        opt = by_id[opt_id]
        updates: dict[str, Any] = {"rank": idx}
        if rec_id is not None:
            updates["recommended"] = opt_id == rec_id
        raw_note = parsed.notes.get(opt_id)
        if isinstance(raw_note, str) and _note_is_safe(state, issue_id=issue.id, candidates=options, note=raw_note):
            updates["explanation"] = " ".join(raw_note.split()).strip()
        ranked.append(opt.model_copy(update=updates))

    ignored_suffix = f" (ignored {len(ignored_ids)} unknown id(s))" if ignored_ids else ""
    step = AgentStep(
        id=step_id,
        run_id=state.run_id,
        stage="reason",
        kind="llm",
        name="reason.rank",
        summary=f"reason.rank: ranked {len(ranked)} option(s){ignored_suffix}",
        status="ok",
        cost=Money.zero(),
        latency_ms=round((time.perf_counter() - started) * 1000),
        at=now(),
    )
    state.steps.append(step)
    state.step_counter += 1
    await persistence.upsert_step(principal, step)
    hooks.emit(state.session_id, StepCompletedEvent(data=step))
    return ranked


# --- Amendments and credits -------------------------------------------------------------------------------------

# Requests the agent quotes through the ledger and executes after consent, one per run.
TRANSACTIONAL_REQUESTS: frozenset[str] = frozenset(
    {"cancel_booking", "cancel_item", "change_dates", "change_room", "name_correction", "issue_credit"}
)
AMENDMENT_REQUESTS: frozenset[str] = frozenset({"change_room", "name_correction", "issue_credit"})
# The detail an amendment cannot go ahead without, by intent; asked for once when missing.
MISSING_DETAIL: dict[str, str] = {"amendment_room": "target_room_type", "amendment_name": "corrected_name"}

_OPTION_KIND: dict[str, Literal["amend_name", "amend_room", "credit"]] = {
    "name_correction": "amend_name",
    "change_room": "amend_room",
    "issue_credit": "credit",
}
_CAPITALISED_RUN_RE = re.compile(r"[A-Z][A-Za-z'’-]+(?:\s+[A-Z][A-Za-z'’-]+){0,3}")
_ROOM_TARGET_CAP_RE = re.compile(r"\bto\s+(?:an?\s+|the\s+)?([A-Z][a-z][\w-]*(?:\s+[A-Z][a-z][\w-]*){0,4})")
_ROOM_TARGET_CI_RE = re.compile(
    r"\bto\s+(?:an?\s+|the\s+)?((?:(?!\bto\b)[A-Za-z0-9][\w-]*)(?:\s+(?!\bto\b)[A-Za-z0-9][\w-]*){0,4})",
    re.IGNORECASE,
)
_ROOM_STOP_WORDS = frozenset({"please", "thanks", "thank", "now", "asap", "booking", "hotel", "room"})
_REQUESTED_DETAIL_RE = re.compile(r"\(requested detail: ([^)]+)\)")
_PLAIN_AMOUNT_RE = re.compile(r"(?<![\w.])([0-9][0-9,]*(?:\.\d{1,2})?)(?![\w.])")
# How close a corrected spelling must be to the booked name; anything further is a name change, not a typo.
NAME_SIMILARITY_FLOOR = 0.75


_NAME_LEADIN_RE = re.compile(
    r"^(?:the\s+)?(?:exact\s+|correct\s+)?(?:spelling|name)(?:\s+should\s+be|\s+is|:)?\s+"
    r"|^(?:it\s+is|it's|should\s+be|change\s+(?:it\s+)?to|please\s+use)\s+",
    re.IGNORECASE,
)


def corrected_name_from_answer(answer: str) -> str | None:
    """The name in a reply such as "Exact spelling is Shruthi Nambiar." (or a lowercase name reply)."""
    runs = [m.group(0) for m in _CAPITALISED_RUN_RE.finditer(answer)]
    multi = [r for r in runs if " " in r]
    picked = multi or runs
    if picked:
        return picked[-1]
    stripped = _NAME_LEADIN_RE.sub("", answer.strip()).strip()
    cleaned = re.sub(r"[^A-Za-z'’\-\s]", " ", stripped).strip()
    words = cleaned.split()
    if 1 <= len(words) <= 4:
        return " ".join(w.capitalize() for w in words)
    return None


def name_correction_params(issue: CaseIssue, travellers: list[str]) -> dict[str, object] | None:
    """Which booked traveller to correct, and to what. None when either is unclear or it is not a spelling fix."""
    from difflib import SequenceMatcher

    names = [n.strip() for n in issue.entities.traveller_names if n.strip()]
    new = [n for n in names if n not in travellers]
    if not new or not travellers:
        return None
    new_name = new[-1]
    booked = [n for n in names if n in travellers]
    if booked:
        traveller = booked[0]
    else:
        traveller = max(travellers, key=lambda t: SequenceMatcher(None, t.lower(), new_name.lower()).ratio())
    if SequenceMatcher(None, traveller.lower(), new_name.lower()).ratio() < NAME_SIMILARITY_FLOOR:
        return None
    return {"traveller": traveller, "new_name": new_name}


def room_change_params(issue: CaseIssue, texts: list[str]) -> dict[str, object] | None:
    """The room asked for: an answer to the room question first, then "... to Deluxe Twin" in the request."""
    answered = _REQUESTED_DETAIL_RE.search(issue.summary)
    if answered:
        return {"room_type": answered.group(1).strip()}
    for text in [issue.summary, *texts]:
        cap = _ROOM_TARGET_CAP_RE.search(text)
        if cap:
            return {"room_type": cap.group(1).strip()}
    for text in [issue.summary, *texts]:
        matches = list(_ROOM_TARGET_CI_RE.finditer(text))
        if matches:
            candidate = matches[-1].group(1).strip().rstrip(".,!?;:")
            words = [w for w in candidate.split() if w.lower() not in _ROOM_STOP_WORDS]
            if words:
                return {"room_type": " ".join(w.capitalize() if w.islower() else w for w in words)}
    return None


def credit_params(issue: CaseIssue, texts: list[str]) -> dict[str, object] | None:
    """The one amount asked for. A model may drop the rupee sign, so the request's own words decide then."""
    from decimal import Decimal, InvalidOperation

    from opsdesk.agent.nlu import extract_amounts

    amounts = extract_amounts(" ".join(issue.entities.amounts))
    if not amounts:
        amounts = extract_amounts(" ".join(texts))
    if not amounts and len(issue.entities.amounts) == 1:
        m = _PLAIN_AMOUNT_RE.search(issue.entities.amounts[0])
        if m:
            raw_num = m.group(1).replace(",", "")
            try:
                minor = int((Decimal(raw_num) * 100).to_integral_value())
                if minor > 0:
                    return {"amount_minor": minor, "reason": issue.summary[:200]}
            except InvalidOperation:
                pass
    if len(amounts) != 1:
        return None
    return {"amount_minor": amounts[0].amount_minor, "reason": issue.summary[:200]}


def amendment_params(issue: CaseIssue, travellers: list[str], texts: list[str]) -> dict[str, object] | None:
    if issue.explicit_request == "name_correction":
        return name_correction_params(issue, travellers)
    if issue.explicit_request == "change_room":
        return room_change_params(issue, texts)
    if issue.explicit_request == "issue_credit":
        return credit_params(issue, texts)
    return None


def generate_amendment_options(
    state: CaseFile, *, issue: CaseIssue, booking_ref: str, quote: LedgerQuote
) -> list[ResolutionOption]:
    """The one option for a complete name correction, room change or credit request: do what was asked."""
    params = quote.params
    if quote.operation_type == "name_correction":
        title = f"Correct the traveller name on {booking_ref} to {params.get('new_name')}"
        explanation = (
            f"Corrects {params.get('traveller')} to {params.get('new_name')} on booking {booking_ref}: "
            f"charge {format_inr(quote.breakdown.charge)}."
        )
    elif quote.operation_type == "change_room":
        title = f"Change the room on {booking_ref} to {params.get('room_type')}"
        explanation = (
            f"Changes booking {booking_ref} to {params.get('room_type')} ({quote.policy_tier_label}): "
            f"charge {format_inr(quote.breakdown.charge)}."
        )
    else:
        title = f"Credit {format_inr(quote.breakdown.refund)} to the agency for {booking_ref}"
        explanation = f"Issues an agency credit of {format_inr(quote.breakdown.refund)} against booking {booking_ref}."
    return [
        ResolutionOption(
            id=deterministic_id("rop", state.run_id, issue.id, _OPTION_KIND[quote.operation_type]),
            issue_id=issue.id,
            kind=_OPTION_KIND[quote.operation_type],
            title=title,
            explanation=explanation,
            quote_id=quote.id,
            charge=quote.breakdown.charge,
            is_requested_action=True,
            is_retention_offer=False,
            recommended=True,
            rank=1,
        )
    ]
