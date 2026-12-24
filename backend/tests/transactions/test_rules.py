"""Boundary cases for the quote contract and transition guards."""

from datetime import timedelta
from itertools import product
from typing import get_args

import pytest

from opsdesk.core.config import get_settings
from opsdesk.core.errors import ProblemError
from opsdesk.core.money import Money
from opsdesk.transactions import rules
from opsdesk.transactions.schemas import Breakdown, OperationState, Quote


def test_full_transition_graph():
    paths = [
        "proposed quoted awaiting_consent consented executing submitted confirmed verified",
        "consented awaiting_approval approved executing failed executing",
        "submitted failed compensating compensated",
        "confirmed failed expired",
        "failed withdrawn",
        "expired quoted",
    ]
    edges = {(left, right) for path in paths for left, right in zip(path.split(), path.split()[1:], strict=False)}
    edges.update(
        (state, end)
        for state in ("awaiting_consent", "consented", "awaiting_approval", "approved")
        for end in ("expired", "withdrawn")
    )
    edges.add(("expired", "withdrawn"))
    for before, after in product(get_args(OperationState), repeat=2):
        if (before, after) in edges:
            rules.check_transition(before, after)
        else:
            with pytest.raises(ProblemError, match="invalid_transition"):
                rules.check_transition(before, after)


@pytest.fixture
def quote(frozen_clock):
    return Quote(
        id="qte_test",
        operation_type="cancel_booking",
        booking_ref="TBOH-418230",
        item_ids=["bki_2", "bki_1"],
        params={"b": 2, "a": 1},
        breakdown=Breakdown(charge=Money.rupees(18400), refund=Money.rupees(36800), fees=Money.zero()),
        policy_version="1",
        policy_tier_label="1 night",
        conditions_text=None,
        quote_hash="",
        created_at=frozen_clock,
        valid_until=frozen_clock + timedelta(minutes=30),
    )


def test_hash_binds_the_quote_and_prices_but_ignores_key_and_item_order(quote):
    digest = rules.quote_hash(quote)
    reverse = quote.model_copy(update={"params": {"a": 1, "b": 2}, "item_ids": list(reversed(quote.item_ids))})
    assert rules.quote_hash(reverse) == digest
    for changes in [
        {"id": "qte_new"},
        {"params": {"a": 1}},
        {"conditions_text": "New terms"},
        {"policy_version": "2"},
        {"breakdown": quote.breakdown.model_copy(update={"charge": Money.zero()})},
    ]:
        assert rules.quote_hash(quote.model_copy(update=changes)) != digest


@pytest.mark.parametrize("field", ["charge", "refund"])
def test_threshold_includes_the_boundary(quote, field):
    limit = Money.rupees(get_settings().approval_threshold_inr)
    assert rules.needs_approval(
        quote.model_copy(update={"breakdown": quote.breakdown.model_copy(update={field: limit})})
    )
    below = quote.breakdown.model_copy(update={field: limit - Money(amount_minor=1)})
    assert not rules.needs_approval(quote.model_copy(update={"breakdown": below}))


def _confirmed_booking(frozen_clock):
    from datetime import date

    from opsdesk.core.types import SourceRef
    from opsdesk.travel.schemas import (
        BookingItem,
        BookingSnapshot,
        CancellationPolicy,
        Hotel,
        PolicyTier,
        Traveller,
    )

    src = SourceRef(kind="booking_system", ref="TBOH-501004", label="Booking", as_of=frozen_clock)
    return BookingSnapshot(
        id="bkg_501004",
        booking_ref="TBOH-501004",
        agency_id="agy_mns",
        status="confirmed",
        lead_traveller="Tariq Al-Mansor",
        total=Money.rupees(55200),
        paid=Money.rupees(55200),
        created_at=frozen_clock - timedelta(days=5),
        travellers=[Traveller(id="trv_1", full_name="Tariq Al-Mansor", type="adult")],
        items=[
            BookingItem(
                id="bki_1",
                type="hotel",
                status="confirmed",
                supplier_id="sup_azure_creek",
                hotel=Hotel(
                    name="Azure Creek Hotel",
                    city="Dubai",
                    country="AE",
                    region="middle_east",
                    timezone="Asia/Dubai",
                    room_type="Deluxe King",
                    board="Room only",
                    nights=3,
                ),
                check_in=date(2026, 12, 26),
                check_out=date(2026, 12, 29),
                check_in_at=frozen_clock + timedelta(days=3),
                price=Money.rupees(55200),
                refundable=True,
            )
        ],
        policy=CancellationPolicy(
            id="pol_1",
            booking_item_id="bki_1",
            version="1",
            timezone="Asia/Dubai",
            tiers=[PolicyTier(from_hours_before_check_in=0, charge_type="nights", value=1, label="1 night")],
            lcd_at=frozen_clock + timedelta(days=1),
            lcd_local="2026-12-19 10:00 +04",
            current_tier_index=0,
            source=src,
        ),
    )


def test_price_supports_name_correction_change_room_and_issue_credit(frozen_clock):
    from opsdesk.transactions.schemas import QuoteInput

    booking = _confirmed_booking(frozen_clock)

    name_q = rules.price(
        QuoteInput(
            operation_type="name_correction",
            booking_ref=booking.booking_ref,
            params={"traveller": "Tariq Al-Mansor", "new_name": "Tariq Al-Mansoor"},
        ),
        booking,
        "qte_name",
    )
    assert name_q.breakdown.charge == Money.zero()
    assert name_q.breakdown.refund == Money.zero()
    assert name_q.policy_tier_label == "name correction"
    assert "Tariq Al-Mansoor" in (name_q.conditions_text or "")

    room_q = rules.price(
        QuoteInput(
            operation_type="change_room",
            booking_ref=booking.booking_ref,
            params={"room_type": "Deluxe Twin"},
        ),
        booking,
        "qte_room",
    )
    assert room_q.breakdown.charge == Money.zero()
    assert room_q.policy_tier_label == "room change at the booked rate"

    credit_q = rules.price(
        QuoteInput(
            operation_type="issue_credit",
            booking_ref=booking.booking_ref,
            params={"amount_minor": 500_000, "reason": "Service recovery"},
        ),
        booking,
        "qte_credit",
    )
    assert credit_q.breakdown.charge == Money.zero()
    assert credit_q.breakdown.refund == Money.rupees(5000)
    assert credit_q.policy_tier_label == "agency credit"

    with pytest.raises(ProblemError, match="policy_violation"):
        rules.price(
            QuoteInput(
                operation_type="issue_credit",
                booking_ref=booking.booking_ref,
                params={"amount_minor": 6_000_000},
            ),
            booking,
            "qte_over",
        )

    with pytest.raises(ProblemError, match="validation_failed"):
        rules.price(
            QuoteInput(
                operation_type="name_correction",
                booking_ref=booking.booking_ref,
                params={"traveller": "Unknown Person", "new_name": "Someone Else"},
            ),
            booking,
            "qte_bad_name",
        )
