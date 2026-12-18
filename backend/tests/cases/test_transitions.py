"""The ticket and escalation transition tables (contract §13), every pair."""

from itertools import product
from typing import get_args

import pytest

from opsdesk.cases.public import EscalationState, TicketStatus
from opsdesk.cases.transitions import check_escalation, check_ticket
from opsdesk.core.errors import ProblemError

TICKET = {
    ("new", "open"), ("open", "pending"), ("pending", "open"),
    ("new", "escalated"), ("open", "escalated"), ("pending", "escalated"), ("escalated", "open"),
    ("new", "resolved"), ("open", "resolved"), ("pending", "resolved"), ("escalated", "resolved"),
    ("resolved", "open"), ("resolved", "closed"),
}  # fmt: skip
ESCALATION = {("open", "accepted"), ("accepted", "resolved"), ("open", "returned"), ("accepted", "returned")}


@pytest.mark.parametrize(("before", "after"), list(product(get_args(TicketStatus), repeat=2)))
def test_ticket_transitions(before: TicketStatus, after: TicketStatus) -> None:
    if (before, after) in TICKET:
        check_ticket(before, after)
    else:
        with pytest.raises(ProblemError, match="invalid_transition"):
            check_ticket(before, after)


@pytest.mark.parametrize(("before", "after"), list(product(get_args(EscalationState), repeat=2)))
def test_escalation_transitions(before: EscalationState, after: EscalationState) -> None:
    if (before, after) in ESCALATION:
        check_escalation(before, after)
    else:
        with pytest.raises(ProblemError, match="invalid_transition"):
            check_escalation(before, after)
