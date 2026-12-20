"""Normalize M3 shared DTOs and legacy stand-in outputs into uniform agent structures.

Keeps agent nodes decoupled from private M3 module internals (respecting lint-imports)
while accepting both M3's real travel/transactions/supply tools and StandinWorld fixtures.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal, cast

from pydantic import BaseModel

from opsdesk.agent.schemas import LedgerOperation, LedgerQuote
from opsdesk.agent.standins import (
    BookingSnapshot,
    CancellationPolicyOutput,
    DateChangeAlternative,
    FindAlternativesOutput,
    PolicyRuleSnapshot,
    PolicyTierSnapshot,
    QuoteOperationOutput,
    WaiverRequestSnapshot,
)
from opsdesk.core import tenancy
from opsdesk.core.money import Money
from opsdesk.core.tenancy import Principal
from opsdesk.core.time import now

_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


def supply_principal(principal: Principal) -> Principal:
    """Return a service principal scoped to the caller's agency when calling M3 staff/system-only supply tools."""
    if principal.role == "agency_user" and principal.agency_id:
        return tenancy.system_principal(principal.agency_id)
    return principal


def _tier_charge(tier: Any, booking: BookingSnapshot | None, *, item_price_minor: int | None = None) -> Money:
    raw_charge = getattr(tier, "charge", None)
    if isinstance(raw_charge, Money):
        return raw_charge
    if isinstance(raw_charge, dict) and "amount_minor" in raw_charge:
        return Money.model_validate(raw_charge)
    charge_type = getattr(tier, "charge_type", "none")
    value = int(getattr(tier, "value", 0) or 0)
    paid_minor = booking.paid.amount_minor if booking is not None else 0
    price = item_price_minor if item_price_minor is not None else paid_minor
    nights = max(1, booking.nights) if booking is not None else 1
    if charge_type == "none" or value == 0:
        amount = 0
    elif charge_type == "nights":
        amount = (price * value + nights - 1) // nights
    elif charge_type == "percent":
        amount = (price * value + 99) // 100
    elif charge_type == "fixed":
        amount = value
    else:
        amount = 0
    # Mirror M3 travel.policy.charge(): ceiling division, clamped to item price and amount paid.
    cap = min(price, paid_minor) if booking is not None else price
    return Money(amount_minor=max(0, min(cap, amount)))


def _normalize_tiers(
    raw_tiers: list[Any], booking: BookingSnapshot | None, *, item_price_minor: int | None = None
) -> list[PolicyTierSnapshot]:
    out: list[PolicyTierSnapshot] = []
    for tier in raw_tiers:
        if isinstance(tier, PolicyTierSnapshot):
            out.append(tier)
            continue
        from_h = getattr(tier, "from_hours_before", None)
        if from_h is None:
            from_h = getattr(tier, "from_hours_before_check_in", 0)
        out.append(
            PolicyTierSnapshot(
                label=str(getattr(tier, "label", "policy")),
                from_hours_before=int(from_h or 0),
                charge=_tier_charge(tier, booking, item_price_minor=item_price_minor),
            )
        )
    return out


def to_booking_snapshot(obj: Any) -> BookingSnapshot | None:
    """Convert either stand-in BookingSnapshot or M3 Booking / BookingSnapshot into agent BookingSnapshot."""
    if obj is None:
        return None
    if isinstance(obj, BookingSnapshot):
        return obj
    booking_ref = getattr(obj, "booking_ref", None)
    if not isinstance(booking_ref, str) or not booking_ref:
        return None

    raw_travellers = getattr(obj, "travellers", None) or []
    travellers = [t if isinstance(t, str) else str(getattr(t, "full_name", "")).strip() for t in raw_travellers]
    travellers = [t for t in travellers if t]

    raw_items = getattr(obj, "items", None) or []
    hotel_item = next((i for i in raw_items if getattr(i, "hotel", None) is not None), None)
    flight_item = next((i for i in raw_items if getattr(i, "flight", None) is not None), None)
    first_item = hotel_item or (raw_items[0] if raw_items else None)

    hotel_obj = getattr(hotel_item, "hotel", None) if hotel_item is not None else None
    hotel_name = str(getattr(hotel_obj, "name", "") or "")
    city = str(getattr(hotel_obj, "city", "") or "")
    nights = int(getattr(hotel_obj, "nights", 1) or 1)
    supplier_id = str(getattr(first_item, "supplier_id", "") or "")

    check_in_at = getattr(hotel_item, "check_in_at", None) if hotel_item is not None else None
    check_in_day = getattr(hotel_item, "check_in", None) if hotel_item is not None else None
    if isinstance(check_in_at, datetime):
        check_in = check_in_at
    elif isinstance(check_in_day, date):
        check_in = datetime.combine(check_in_day, time(15, 0), tzinfo=UTC)
    else:
        created_at = getattr(obj, "created_at", None)
        check_in = created_at if isinstance(created_at, datetime) else now()

    paid_raw = getattr(obj, "paid", None)
    paid = paid_raw if isinstance(paid_raw, Money) else Money.zero()

    raw_status = str(getattr(obj, "status", "confirmed"))
    if raw_status in ("cancelled", "partially_cancelled"):
        status: Literal["confirmed", "cancelled", "on_request"] = "cancelled"
    elif raw_status == "on_request":
        status = "on_request"
    else:
        status = "confirmed"

    notes: list[str] = []
    agency_notes = getattr(obj, "agency_notes", None)
    if isinstance(agency_notes, str) and agency_notes.strip():
        notes.append(agency_notes.strip())
    if flight_item is not None and getattr(flight_item, "flight", None) is not None:
        fl = flight_item.flight
        notes.append(f"Flight {fl.carrier} {fl.number} {fl.origin}-{fl.destination}, PNR {fl.pnr}")
    note = "; ".join(notes) if notes else None

    base = BookingSnapshot(
        ref=booking_ref,
        agency_id=str(getattr(obj, "agency_id", "") or ""),
        travellers=travellers,
        hotel=hotel_name,
        city=city,
        supplier_id=supplier_id,
        nights=max(1, nights),
        paid=paid,
        check_in=check_in,
        status=status,
        item_ids=[str(getattr(i, "id", "")) for i in raw_items if getattr(i, "id", None)],
        note=note,
        policy=[],
    )

    raw_policy = getattr(obj, "policy", None)
    if raw_policy is not None and hasattr(raw_policy, "tiers"):
        hotel_price_obj = getattr(hotel_item, "price", None) if hotel_item is not None else None
        hotel_price_minor = hotel_price_obj.amount_minor if isinstance(hotel_price_obj, Money) else None
        base = base.model_copy(
            update={"policy": _normalize_tiers(list(raw_policy.tiers), base, item_price_minor=hotel_price_minor)}
        )
    return base


def to_bookings_list(obj: Any) -> list[BookingSnapshot]:
    """Convert SearchBookingsOutput or M3 SearchResult into a list of BookingSnapshots."""
    if obj is None:
        return []
    raw_bookings = getattr(obj, "bookings", None)
    if not isinstance(raw_bookings, list):
        return []
    out: list[BookingSnapshot] = []
    for item in raw_bookings:
        snap = to_booking_snapshot(item)
        if snap is not None:
            out.append(snap)
    return out


def to_policy_output(
    obj: Any,
    *,
    booking_ref: str | None = None,
    booking: BookingSnapshot | None = None,
) -> CancellationPolicyOutput | None:
    """Convert either stand-in CancellationPolicyOutput or M3 CancellationPolicy."""
    if obj is None:
        return None
    if isinstance(obj, CancellationPolicyOutput):
        return obj
    raw_tiers = getattr(obj, "tiers", None)
    if not isinstance(raw_tiers, list) or not raw_tiers:
        return None

    tiers = _normalize_tiers(raw_tiers, booking)
    idx = int(getattr(obj, "current_tier_index", 0) or 0)
    idx = max(0, min(idx, len(tiers) - 1))
    current_tier = tiers[idx]

    lcd_at = getattr(obj, "lcd_at", None) or getattr(obj, "lcd", None)
    lcd = lcd_at if isinstance(lcd_at, datetime) else now()

    ref = booking_ref or (booking.ref if booking is not None else "") or str(getattr(obj, "booking_ref", "") or "")
    hours_until = (booking.check_in - now()).total_seconds() / 3600.0 if booking is not None else 0.0
    version = str(getattr(obj, "version", None) or getattr(obj, "policy_version", None) or "pol_v1")

    return CancellationPolicyOutput(
        booking_ref=ref,
        policy_version=version,
        tiers=tiers,
        current_tier=current_tier,
        lcd=lcd,
        hours_until_check_in=round(hours_until, 2),
    )


def to_refunds_list(obj: Any) -> list[dict[str, Any]] | None:
    """Convert RefundsOutput or M3 Refunds wrapper into normalized refund dicts."""
    if obj is None or not hasattr(obj, "refunds"):
        return None
    raw_refunds = getattr(obj, "refunds", None)
    if not isinstance(raw_refunds, list):
        return None
    current = now()
    out: list[dict[str, Any]] = []
    for rf in raw_refunds:
        dumped = rf.model_dump(mode="json") if isinstance(rf, BaseModel) else dict(rf)
        if "ref" not in dumped and "refund_ref" in dumped:
            dumped["ref"] = dumped["refund_ref"]
        if dumped.get("status") == "completed":
            dumped["status"] = "settled"
        if "age_days" not in dumped:
            history = getattr(rf, "history", None) or []
            if history:
                first_at = getattr(history[0], "at", None)
                if isinstance(first_at, datetime):
                    dumped["age_days"] = max(0, int((current - first_at).total_seconds() // 86400))
                else:
                    dumped["age_days"] = 0
            else:
                dumped["age_days"] = 0
        out.append(dumped)
    return out


def to_payments_list(obj: Any) -> list[dict[str, Any]] | None:
    """Convert PaymentsOutput or M3 Payments wrapper into normalized payment dicts."""
    if obj is None or not hasattr(obj, "payments"):
        return None
    raw_payments = getattr(obj, "payments", None)
    if not isinstance(raw_payments, list):
        return None
    return [p.model_dump(mode="json") if isinstance(p, BaseModel) else dict(p) for p in raw_payments]


def to_side_conversations_list(obj: Any) -> list[dict[str, Any]] | None:
    """Convert SideConversationsOutput or M3 Conversations wrapper into normalized dicts."""
    if obj is None or not hasattr(obj, "conversations"):
        return None
    raw_convs = getattr(obj, "conversations", None)
    if not isinstance(raw_convs, list):
        return None
    current = now()
    out: list[dict[str, Any]] = []
    for conv in raw_convs:
        dumped = conv.model_dump(mode="json") if isinstance(conv, BaseModel) else dict(conv)
        if "hours_since_supplier_reply" not in dumped:
            last_at = getattr(conv, "last_message_at", None) or getattr(conv, "created_at", None)
            waiting = dumped.get("status") in ("awaiting_reply", "awaiting_supplier", "open")
            if isinstance(last_at, datetime) and waiting:
                dumped["hours_since_supplier_reply"] = round(max(0.0, (current - last_at).total_seconds() / 3600.0), 2)
        out.append(dumped)
    return out


def to_reconfirm_dict(
    obj: Any,
    *,
    booking_ref: str | None = None,
    booking: BookingSnapshot | None = None,
) -> dict[str, Any] | None:
    """Convert ReconfirmBookingOutput or M3 ReconfirmResult into a normalized dict."""
    if obj is None:
        return None
    if not hasattr(obj, "hotel_confirmation_no") or not hasattr(obj, "status"):
        return None
    dumped = obj.model_dump(mode="json") if isinstance(obj, BaseModel) else dict(obj)
    if "booking_ref" not in dumped:
        dumped["booking_ref"] = booking_ref or (booking.ref if booking is not None else "")
    if "hotel" not in dumped:
        dumped["hotel"] = booking.hotel if booking is not None else ""
    if "supplier_id" not in dumped:
        dumped["supplier_id"] = booking.supplier_id if booking is not None else ""
    if dumped.get("status") == "unconfirmed":
        dumped["status"] = "pending"
    return dumped


def to_flight_dict(obj: Any) -> dict[str, Any] | None:
    """Convert FlightStatusSnapshot or M3 FlightStatus into a normalized dict."""
    if obj is None:
        return None
    if not (hasattr(obj, "carrier") and hasattr(obj, "number") and hasattr(obj, "status")):
        return None
    dumped = obj.model_dump(mode="json") if isinstance(obj, BaseModel) else dict(obj)
    return dumped


def to_advisories_list(obj: Any) -> list[dict[str, Any]] | None:
    """Convert AdvisoriesOutput or M3 Advisories wrapper into normalized advisory dicts."""
    if obj is None or not hasattr(obj, "advisories"):
        return None
    raw_adv = getattr(obj, "advisories", None)
    if not isinstance(raw_adv, list):
        return None
    return [a.model_dump(mode="json") if isinstance(a, BaseModel) else dict(a) for a in raw_adv]


def to_alternatives_output(
    obj: Any,
    *,
    booking_ref: str | None = None,
    booking: BookingSnapshot | None = None,
) -> FindAlternativesOutput | None:
    """Convert FindAlternativesOutput or M3 Options(alternatives=[Alternative])."""
    if obj is None:
        return None
    if isinstance(obj, FindAlternativesOutput):
        return obj
    raw_alts = getattr(obj, "alternatives", None)
    if not isinstance(raw_alts, list):
        return None

    ref = booking_ref or (booking.ref if booking is not None else "")
    nights = booking.nights if booking is not None else 1
    hotel = booking.hotel if booking is not None else ""
    date_change: DateChangeAlternative | None = None
    for alt in raw_alts:
        if getattr(alt, "kind", None) == "date_change" and getattr(alt, "available", False):
            desc = str(getattr(alt, "description", "") or "")
            match = _ISO_DATE_RE.search(desc)
            if match:
                new_ci = date.fromisoformat(match.group(1))
            elif booking is not None:
                new_ci = (booking.check_in + timedelta(days=1)).date()
            else:
                new_ci = (now() + timedelta(days=1)).date()
            new_co = new_ci + timedelta(days=max(1, nights))
            diff = getattr(alt, "price_difference", None)
            price_diff = diff if isinstance(diff, Money) else Money.zero()
            date_change = DateChangeAlternative(
                available=True,
                new_check_in=new_ci.isoformat(),
                new_check_out=new_co.isoformat(),
                nights=max(1, nights),
                same_rate=price_diff.amount_minor == 0,
                price_difference=price_diff,
                hotel=hotel,
                note=desc or None,
            )
            break
    return FindAlternativesOutput(booking_ref=ref, date_change=date_change)


def to_ledger_operation(obj: Any) -> LedgerOperation | None:
    """Convert stand-in LedgerOperation or M3 transactions.Operation."""
    if obj is None:
        return None
    if isinstance(obj, LedgerOperation):
        return obj
    if isinstance(obj, BaseModel) and hasattr(obj, "quote") and hasattr(obj, "booking_ref") and hasattr(obj, "state"):
        return LedgerOperation.model_validate(obj.model_dump(mode="json"))
    return None


def to_quote_output(obj: Any) -> QuoteOperationOutput | None:
    """Convert stand-in QuoteOperationOutput or M3 transactions.tools.QuoteOperationOutput."""
    if obj is None:
        return None
    if isinstance(obj, QuoteOperationOutput):
        return obj
    raw_quote = getattr(obj, "quote", None)
    raw_op = getattr(obj, "operation", None)
    if raw_quote is None or raw_op is None:
        return None
    quote = (
        raw_quote
        if isinstance(raw_quote, LedgerQuote)
        else LedgerQuote.model_validate(raw_quote.model_dump(mode="json"))
    )
    op = to_ledger_operation(raw_op)
    if op is None:
        return None
    return QuoteOperationOutput(quote=quote, operation=op)


def to_waiver_snapshot(
    obj: Any,
    *,
    agency_id: str = "",
    supplier_id: str = "",
) -> WaiverRequestSnapshot | None:
    """Convert stand-in WaiverRequestSnapshot or M3 supply.WaiverRequest."""
    if obj is None:
        return None
    if isinstance(obj, WaiverRequestSnapshot):
        return obj
    if not (hasattr(obj, "id") and hasattr(obj, "booking_ref") and hasattr(obj, "state")):
        return None
    waiver_ref = getattr(obj, "waiver_ref", None) or obj.id
    raw_state = str(getattr(obj, "state", "requested"))
    state = cast(
        Literal["requested", "approved", "declined", "info_requested"],
        raw_state if raw_state in ("requested", "approved", "declined", "info_requested") else "requested",
    )
    return WaiverRequestSnapshot(
        id=str(obj.id),
        waiver_ref=str(waiver_ref),
        booking_ref=str(obj.booking_ref),
        agency_id=str(getattr(obj, "agency_id", None) or agency_id),
        supplier_id=str(getattr(obj, "supplier_id", None) or supplier_id),
        item_ids=list(getattr(obj, "item_ids", None) or []),
        reason_code=str(getattr(obj, "reason_code", "force_majeure_airspace")),
        evidence_document_ids=list(getattr(obj, "evidence_document_ids", None) or []),
        side_conversation_id=getattr(obj, "side_conversation_id", None),
        state=state,
        decided_at=getattr(obj, "decided_at", None),
        conditions=getattr(obj, "conditions", None),
    )


_SCALAR_RULE_KEYS = frozenset({"days", "hours", "amount", "amount_minor", "threshold", "limit"})


def _normalize_policy_rule_value(raw_rule: dict[str, Any]) -> Any:
    """Extract a stand-in-compatible scalar or eligibility dict from M3's PolicyRule.rule mapping."""
    if "value" in raw_rule:
        return raw_rule["value"]
    if len(raw_rule) == 1:
        only_key, only_val = next(iter(raw_rule.items()))
        if only_key in _SCALAR_RULE_KEYS and isinstance(only_val, (int, float)) and not isinstance(only_val, bool):
            return only_val
    normalized = dict(raw_rule)
    if "eligible" not in normalized:
        if isinstance(normalized.get("enabled"), bool):
            normalized["eligible"] = normalized["enabled"]
        elif "evidence_required" in normalized or "requires_evidence" in normalized:
            normalized["eligible"] = True
    if "requires_evidence" not in normalized and "evidence_required" in normalized:
        normalized["requires_evidence"] = bool(normalized["evidence_required"])
    return normalized


def to_policy_rule_snapshot(obj: Any) -> PolicyRuleSnapshot | None:
    """Convert stand-in PolicyRuleSnapshot or M3 knowledge.PolicyRule."""
    if obj is None:
        return None
    if isinstance(obj, PolicyRuleSnapshot):
        return obj
    code = getattr(obj, "code", None)
    raw_rule = getattr(obj, "rule", None)
    if not isinstance(code, str) or not code or not isinstance(raw_rule, dict):
        return None
    return PolicyRuleSnapshot(
        code=code,
        title=str(getattr(obj, "title", None) or code),
        value=_normalize_policy_rule_value(raw_rule),
        summary=str(getattr(obj, "description", None) or getattr(obj, "summary", None) or ""),
        version=str(getattr(obj, "version", None) or "kb_v1"),
    )


def to_kb_hits_list(obj: Any) -> list[dict[str, Any]] | None:
    """Convert stand-in KbSearchOutput or M3 knowledge.tools.SearchOutput into normalized hit dicts."""
    if obj is None or not hasattr(obj, "hits"):
        return None
    raw_hits = getattr(obj, "hits", None)
    if not isinstance(raw_hits, list):
        return None
    return [h.model_dump(mode="json") if isinstance(h, BaseModel) else dict(h) for h in raw_hits]
