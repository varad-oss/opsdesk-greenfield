"""The hotel fixes the local check-in. Tier lengths are elapsed hours before that instant."""

import itertools
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from opsdesk.core.errors import ProblemError
from opsdesk.core.money import Money
from opsdesk.core.time import now, to_utc
from opsdesk.core.types import SourceRef
from opsdesk.travel.schemas import BookingItem, CancellationPolicy, PolicyTerms, PolicyTier


def evaluate(
    terms: PolicyTerms, item: BookingItem, at: datetime | None = None, *, booked_at: datetime | None = None
) -> CancellationPolicy:
    if item.id != terms.booking_item_id or not item.check_in_at:
        raise ProblemError("policy_violation", detail="This policy needs a matching check-in.")
    as_of = to_utc(at or now())
    arrival = to_utc(item.check_in_at)
    tiers = terms.tiers
    # Tiers are ordered from farthest to nearest arrival. At a cutoff the next tier applies.
    if not item.refundable:
        tiers = [PolicyTier(from_hours_before_check_in=0, charge_type="percent", value=100, label="Non-refundable")]
    if tiers[-1].to_hours_before_check_in is not None or any(
        a.to_hours_before_check_in != b.from_hours_before_check_in
        or a.from_hours_before_check_in <= b.from_hours_before_check_in
        for a, b in itertools.pairwise(tiers)
    ):
        raise ProblemError("policy_violation", detail="Cancellation windows must be contiguous.")
    index = 0
    for n, tier in enumerate(tiers):
        end = tier.to_hours_before_check_in
        if end is None or as_of < arrival - timedelta(hours=end):
            index = n
            break
    else:
        raise ProblemError("policy_violation", detail="No applicable cancellation tier.")
    cutoff = tiers[0].to_hours_before_check_in if tiers[0].charge_type == "none" else None
    # No free window means the deadline passed at purchase.
    lcd = arrival - timedelta(hours=cutoff or 0) if tiers[0].charge_type == "none" else to_utc(booked_at or as_of)
    return CancellationPolicy(
        **terms.model_dump(exclude={"tiers"}),
        tiers=tiers,
        lcd_at=lcd,
        lcd_local=lcd.astimezone(ZoneInfo(terms.timezone)).isoformat(),
        current_tier_index=index,
        source=SourceRef(kind="booking_system", ref=terms.id, label=f"Cancellation terms {terms.version}", as_of=as_of),
    )


def charge(policy: CancellationPolicy, item: BookingItem, paid: Money) -> Money:
    """Round fractions of a paise up, and never charge more than the item or payment."""
    if policy.booking_item_id != item.id or item.hotel is None:
        raise ProblemError("policy_violation")
    tier = policy.tiers[policy.current_tier_index]
    price = item.price.amount_minor
    match tier.charge_type:
        case "none":
            value = 0
        case "fixed":
            value = tier.value
        case "percent":
            value = (price * tier.value + 99) // 100
        case "nights":
            value = (price * tier.value + item.hotel.nights - 1) // item.hotel.nights
    return Money(amount_minor=max(0, min(price, paid.amount_minor, value)))
