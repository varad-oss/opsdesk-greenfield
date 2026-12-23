"""Consent manager: ConsentRequest creation, validation, superseding, and deterministic NL parsing.

Owns the consent lifecycle (contract §8.6, §8.10, §9.3, §13) so API routes and graph nodes share
one authoritative implementation.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from opsdesk.agent.schemas import ConsentCondition, ConsentRequest, LedgerOperation
from opsdesk.core.errors import ProblemError
from opsdesk.core.money import Money
from opsdesk.core.time import UtcDatetime, now

ConsentDecisionLiteral = Literal["approved", "declined"]

_BOOKING_REF_RE = re.compile(r"\bTBOH-\d{6}\b", re.IGNORECASE)
_AMOUNT_MENTION_RE = re.compile(r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d{1,2})?)", re.IGNORECASE)
_SPACE_RE = re.compile(r"\s+")
_PUNCT_EDGE_RE = re.compile(r"^[\s.,!;:–—-]+|[\s.,!;:–—-]+$")

# Strict, anchored deterministic patterns for natural-language consent (zero model calls).
_APPROVE_RE = re.compile(
    r"^(?:"
    r"(?:yes|yep|yeah|yup|ok|okay|sure)(?:\s*,?\s*(?:please\s+)?(?:please|thanks|thank you|go ahead|proceed|"
    r"approve|approved|confirm|confirmed|do it|cancel it|cancel the booking|change the dates?|"
    r"go ahead and (?:cancel(?: it)?|change(?: the)? dates?)|"
    r"proceed with (?:the )?(?:cancellation|date change|amendment)))?"
    r"|(?:please\s+)?(?:go ahead|proceed|approve|confirm)"
    r"(?:\s*,?\s*(?:please|now|and (?:cancel(?: it)?|change(?: the)? dates?)|cancel it|change the dates?|"
    r"with (?:the )?(?:cancellation|date change|amendment)))?"
    r"|(?:i\s+)?(?:approve|confirm)(?:\s+(?:this|it|the cancellation|the date change|the amendment|the charge))?"
    r"|approved|confirmed|do it"
    r")$",
    re.IGNORECASE,
)

_DECLINE_RE = re.compile(
    r"^(?:"
    r"(?:no|nope|nah)(?:\s*,?\s*(?:please\s+)?(?:thanks|thank you|please|don'?t|do not|"
    r"don'?t cancel(?: it)?|do not cancel(?: it)?|don'?t change(?: the)? dates?|do not change(?: the)? dates?|"
    r"don'?t proceed|do not proceed|stop|decline|cancel that|"
    r"keep it|keep the booking|keep the original dates?))?"
    r"|(?:please\s+)?(?:don'?t|do not)(?:\s+(?:cancel(?: it)?|change(?: the)? dates?|proceed|do it|go ahead))?"
    r"|(?:i\s+)?(?:decline|reject)(?:\s+(?:this|it|the cancellation|the date change|the amendment))?"
    r"|declined|stop|abort|withdraw|never\s*mind|cancel that|cancel the request|"
    r"keep (?:it|the booking|the original dates?)"
    r")$",
    re.IGNORECASE,
)

_OPERATION_CONTEXT_RE = re.compile(
    r"\b(?:cancel|cancellation|amend|amendment|date change|rebook|refund|charge|fee|booking|tier|TBOH-\d{6})\b",
    re.IGNORECASE,
)


def _format_inr(money: Money) -> str:
    rupees = money.amount_minor // 100
    paise = money.amount_minor % 100
    if paise:
        return f"₹{rupees:,}.{paise:02d}"
    return f"₹{rupees:,}"


@dataclass(frozen=True)
class ValidationOutcome:
    """Result of validating a consent decision against a ConsentRequest."""

    request: ConsentRequest
    idempotent: bool = False
    expired: bool = False


def create_request(
    operation: LedgerOperation,
    *,
    session_id: str,
    issue_id: str,
    request_id: str,
    booking_label: str | None = None,
    created_at: UtcDatetime | None = None,
    offer_waiver_condition: bool = False,
) -> ConsentRequest:
    """Build a pending ConsentRequest bound to `operation.quote.quote_hash`.

    Always offers `max_charge` equal to the quoted charge, offers `waiver_approved` when the quote
    depends on a waiver or an eligible waiver option is presented, and includes `Quote.conditions_text`
    verbatim in `summary_text`.
    """
    quote = operation.quote
    charge = quote.breakdown.charge
    refund = quote.breakdown.refund

    conditions_offered: list[ConsentCondition] = [
        ConsentCondition(type="max_charge", value=charge),
    ]
    waiver_dependent = (
        offer_waiver_condition
        or bool(quote.breakdown.waiver_applied)
        or bool(quote.params.get("waiver_id"))
        or bool(quote.params.get("requires_waiver"))
        or operation.type == "apply_waiver"
    )
    if waiver_dependent:
        waiver_val = str(
            quote.breakdown.waiver_applied
            or quote.params.get("waiver_id")
            or ("waiver.force_majeure.airspace" if offer_waiver_condition else "required")
        )
        conditions_offered.append(ConsentCondition(type="waiver_approved", value=waiver_val))

    target = booking_label or operation.booking_ref
    op_verb = operation.type.replace("_", " ").capitalize()
    if operation.type == "change_dates":
        base_summary = f"{op_verb} {target} ({quote.policy_tier_label}): charge {_format_inr(charge)}."
    elif operation.type in ("name_correction", "change_room"):
        base_summary = f"{op_verb} on {target}: charge {_format_inr(charge)}."
    elif operation.type == "issue_credit":
        base_summary = f"Agency credit of {_format_inr(refund)} on {target}."
    else:
        base_summary = (
            f"{op_verb} {target} under '{quote.policy_tier_label}' tier: "
            f"charge {_format_inr(charge)}, refund {_format_inr(refund)}."
        )
    conditions_text = (quote.conditions_text or "").strip()
    if conditions_text and conditions_text not in base_summary:
        summary_text = f"{base_summary} Conditions: {conditions_text}"
    else:
        summary_text = base_summary

    return ConsentRequest(
        id=request_id,
        session_id=session_id,
        issue_id=issue_id,
        operation_id=operation.id,
        quote_hash=quote.quote_hash,
        summary_text=summary_text,
        charge=charge,
        conditions_offered=conditions_offered,
        state="pending",
        created_at=created_at or now(),
    )


def validate_decision(
    request: ConsentRequest,
    decision: ConsentDecisionLiteral,
    quote_hash: str,
    *,
    at: UtcDatetime | None = None,
    quote_valid_until: UtcDatetime | None = None,
) -> ValidationOutcome:
    """Validate a consent decision against state, quote_hash, and quote expiry.

    - Repeating the same decision is idempotent.
    - Any other decision on a non-pending request raises `invalid_transition` (409).
    - A mismatched `quote_hash` raises `consent_mismatch` (409).
    - A decision after `quote_valid_until` marks the request `expired` (caller triggers requote).
    """
    current_time = at or now()
    if request.state == decision and quote_hash == request.quote_hash:
        return ValidationOutcome(request=request, idempotent=True)
    if quote_hash != request.quote_hash and request.state in ("pending", decision):
        raise ProblemError("consent_mismatch", detail="The quote changed; review the new quote before deciding.")
    if request.state != "pending":
        raise ProblemError("invalid_transition", detail=f"The consent request is already {request.state}.")
    if quote_valid_until is not None and quote_valid_until < current_time:
        return ValidationOutcome(request=request.model_copy(update={"state": "expired"}), expired=True)
    return ValidationOutcome(request=request.model_copy(update={"state": decision}))


def supersede(
    old_request: ConsentRequest,
    new_operation: LedgerOperation,
    *,
    request_id: str,
    booking_label: str | None = None,
    created_at: UtcDatetime | None = None,
) -> tuple[ConsentRequest, ConsentRequest]:
    """Mark `old_request` superseded and create a new pending request bound to `new_operation`."""
    superseded_old = old_request.model_copy(update={"state": "superseded"})
    new_request = create_request(
        new_operation,
        session_id=old_request.session_id,
        issue_id=old_request.issue_id,
        request_id=request_id,
        booking_label=booking_label,
        created_at=created_at,
    )
    return superseded_old, new_request


_ZERO_CHARGE_RE = re.compile(
    r"\b(?:no charge|zero charge|free cancellation|free of charge|without charge)\b",
    re.IGNORECASE,
)


def _assistant_restated_request(message: str, request: ConsentRequest) -> bool:
    """True when the assistant's last message restated both the operation context and the charge."""
    if not _OPERATION_CONTEXT_RE.search(message):
        return False
    formatted = _format_inr(request.charge)
    if formatted in message:
        return True
    rupees = request.charge.amount_minor // 100
    paise = request.charge.amount_minor % 100
    if request.charge.amount_minor == 0 and _ZERO_CHARGE_RE.search(message):
        return True
    amount_forms = [f"{rupees:,}.{paise:02d}", f"{rupees}.{paise:02d}"] if paise else [f"{rupees:,}", str(rupees)]
    pattern = r"(?<!\d)(?:₹|rs\.?|inr)\s*(?:" + "|".join(re.escape(f) for f in amount_forms) + r")(?!\d)"
    return bool(re.search(pattern, message, re.IGNORECASE))


def natural_language_decision(
    text: str,
    pending_requests: Sequence[ConsentRequest],
    *,
    last_assistant_message: str | None = None,
) -> ConsentDecisionLiteral | None:
    """Deterministically parse a natural-language consent reply without calling a model.

    Decides ONLY when:
    - Exactly one ConsentRequest is currently `pending`,
    - If `last_assistant_message` is provided, it restated the operation and exact charge, and
    - `text` is an unambiguous approval or decline (no questions, no new requests, no contradictory
      negations like "no, go ahead", and no conflicting amount).
    Returns `"approved"`, `"declined"`, or `None` (ambiguous — caller should keep waiting and ask
    the user to use the consent card).
    """
    pending = [r for r in pending_requests if r.state == "pending"]
    if len(pending) != 1:
        return None
    target = pending[0]

    if last_assistant_message is not None and not _assistant_restated_request(last_assistant_message, target):
        return None

    raw = text.strip()
    if not raw or "?" in raw or "\n" in raw:
        return None
    if _BOOKING_REF_RE.search(raw):
        return None

    # Reject if the user states a currency amount that differs from the pending charge.
    for match in _AMOUNT_MENTION_RE.finditer(raw):
        numeric = match.group(1).replace(",", "")
        try:
            mentioned_minor = round(float(numeric) * 100)
        except ValueError:
            return None
        if mentioned_minor != target.charge.amount_minor:
            return None

    normalized = _PUNCT_EDGE_RE.sub("", _SPACE_RE.sub(" ", raw))
    if not normalized:
        return None

    if _APPROVE_RE.fullmatch(normalized):
        return "approved"
    if _DECLINE_RE.fullmatch(normalized):
        return "declined"
    return None
