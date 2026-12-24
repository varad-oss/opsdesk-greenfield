"""Pure ledger rules. No mutation is authorized by a client-provided amount."""

import hashlib
import json
from datetime import timedelta

from opsdesk.core.config import get_settings
from opsdesk.core.errors import ProblemError
from opsdesk.core.money import Money
from opsdesk.core.time import now
from opsdesk.transactions.schemas import (
    Breakdown,
    Consent,
    OperationState,
    Quote,
    QuoteInput,
)
from opsdesk.travel.public import BookingSnapshot, cancellation_charge

TRANSITIONS: dict[OperationState, set[OperationState]] = {
    "proposed": {"quoted"},
    "quoted": {"awaiting_consent"},
    "awaiting_consent": {"consented", "withdrawn", "expired"},
    "consented": {"awaiting_approval", "executing", "withdrawn", "expired"},
    "awaiting_approval": {"approved", "withdrawn", "expired"},
    "approved": {"executing", "withdrawn", "expired"},
    "executing": {"submitted", "failed"},
    "submitted": {"confirmed", "failed"},
    "confirmed": {"verified", "failed"},
    "expired": {"quoted", "withdrawn"},
    "failed": {"executing", "compensating", "expired", "withdrawn"},
    "compensating": {"compensated"},
}


def check_transition(before: OperationState, after: OperationState) -> None:
    if after not in TRANSITIONS.get(before, set()):
        raise ProblemError("invalid_transition", detail=f"Cannot move from {before} to {after}.")


def quote_hash(quote: Quote) -> str:
    canonical = quote.model_dump(
        mode="json",
        include={"operation_type", "booking_ref", "params", "breakdown", "policy_version", "conditions_text"},
    )
    canonical.update(quote_id=quote.id, item_ids=sorted(quote.item_ids))
    payload = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def price(
    request: QuoteInput,
    booking: BookingSnapshot,
    quote_id: str,
    waiver_ref: str | None = None,
    conditions_text: str | None = None,
) -> Quote:
    """The current mock has one hotel item per booking. Refuse any unsupported or ambiguous request."""
    policy = booking.policy
    if booking.status != "confirmed" or not policy or len(booking.items) != 1:
        raise ProblemError("policy_violation", detail="A single confirmed hotel booking is required.")
    item = booking.items[0]
    at = now()
    if not item.hotel or not item.check_in_at or item.check_in_at <= at or item.status != "confirmed":
        raise ProblemError("policy_violation", detail="This stay cannot be changed.")
    if request.item_ids not in ([], [item.id]) or (request.operation_type == "cancel_item" and not request.item_ids):
        raise ProblemError("validation_failed", detail="Select the booked hotel item.")
    tier = policy.tiers[policy.current_tier_index]
    until = min(at + timedelta(minutes=30), item.check_in_at)
    if tier.to_hours_before_check_in is not None:
        until = min(until, item.check_in_at - timedelta(hours=tier.to_hours_before_check_in))
    if until <= at:
        raise ProblemError("quote_expired")
    tier_label = tier.label
    if request.operation_type in ("cancel_booking", "cancel_item"):
        if request.params.keys() - {"waiver_id"} or ("waiver_id" in request.params and not waiver_ref):
            raise ProblemError("policy_violation", detail="Only a supplier-approved waiver can alter the charge.")
        charge = Money.zero() if waiver_ref else cancellation_charge(policy, item, booking.paid)
        refund = booking.paid - charge
    elif request.operation_type == "change_dates":
        if (
            item.supplier_id != "sup_azure_creek"
            or item.check_in is None
            or request.params != {"check_in": (item.check_in + timedelta(days=1)).isoformat()}
        ):
            raise ProblemError("policy_violation", detail="Only the available next-day same-rate stay may be selected.")
        charge = refund = Money.zero()
    elif request.operation_type == "name_correction":
        if request.params.keys() - {"traveller", "new_name"}:
            raise ProblemError("validation_failed", detail="Only traveller and new_name may be specified.")
        old_name = str(request.params.get("traveller") or "")
        new_name = str(request.params.get("new_name") or "").strip()
        traveller_names = {t.full_name for t in booking.travellers}
        if old_name not in traveller_names or not new_name or new_name == old_name:
            raise ProblemError("validation_failed", detail="Name the booked traveller and the corrected spelling.")
        charge = refund = Money.zero()
        tier_label = "name correction"
        conditions_text = conditions_text or f"Traveller name {old_name} corrected to {new_name}"
    elif request.operation_type == "change_room":
        if request.params.keys() - {"room_type"}:
            raise ProblemError("validation_failed", detail="Only room_type may be specified.")
        room = str(request.params.get("room_type") or "").strip()
        if not room:
            raise ProblemError("validation_failed", detail="Name the room type to change to.")
        charge = refund = Money.zero()
        tier_label = "room change at the booked rate"
        conditions_text = conditions_text or f"New room: {room}, at the booked rate"
    elif request.operation_type == "issue_credit":
        if request.params.keys() - {"amount_minor", "reason"}:
            raise ProblemError("validation_failed", detail="Only amount_minor and reason may be specified.")
        raw = request.params.get("amount_minor")
        amount = raw if isinstance(raw, int) and not isinstance(raw, bool) else 0
        if amount <= 0 or amount > booking.paid.amount_minor:
            raise ProblemError("policy_violation", detail="A credit must be positive and no more than the amount paid.")
        charge = Money.zero()
        refund = Money(amount_minor=amount)
        tier_label = "agency credit"
        reason = str(request.params.get("reason") or "").strip()
        conditions_text = conditions_text or (
            f"Agency credit for {booking.booking_ref}" + (f": {reason}" if reason else "")
        )
    else:
        raise ProblemError("policy_violation", detail="The booking provider does not support this operation.")
    quote = Quote(
        id=quote_id,
        operation_type=request.operation_type,
        booking_ref=booking.booking_ref,
        item_ids=[item.id],
        params=request.params,
        breakdown=Breakdown(charge=charge, refund=refund, fees=Money.zero(), waiver_applied=waiver_ref),
        policy_version=policy.version,
        policy_tier_label=tier_label,
        conditions_text=conditions_text,
        created_at=at,
        valid_until=until,
        quote_hash="",
    )
    return quote.model_copy(update={"quote_hash": quote_hash(quote)})


def needs_approval(quote: Quote) -> bool:
    threshold = Money.rupees(get_settings().approval_threshold_inr)
    return max(quote.breakdown.charge, quote.breakdown.refund) >= threshold


def check_consent(consent: Consent, quote: Quote) -> None:
    if consent.decision != "approved" or consent.revoked_at is not None:
        raise ProblemError("consent_required")
    if consent.quote_hash != quote.quote_hash:
        raise ProblemError("consent_mismatch")
    if now() >= min(consent.expires_at, quote.valid_until):
        raise ProblemError("quote_expired")
    for condition in consent.conditions:
        if condition.type == "max_charge":
            if not isinstance(condition.value, Money) or quote.breakdown.charge > condition.value:
                raise ProblemError("consent_mismatch", detail="The charge exceeds the consent limit.")
        else:
            waiver = quote.breakdown.waiver_applied
            if not waiver or condition.value not in (None, waiver, quote.params.get("waiver_id")):
                raise ProblemError("consent_mismatch", detail="The requested waiver has not been applied.")
