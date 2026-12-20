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
