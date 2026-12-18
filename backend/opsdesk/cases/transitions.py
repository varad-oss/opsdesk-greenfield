"""Ticket and escalation state machines (contract §13)."""

from opsdesk.cases.schemas import EscalationState, TicketStatus
from opsdesk.core.errors import ProblemError

_TICKET: dict[TicketStatus, frozenset[TicketStatus]] = {
    "new": frozenset({"open", "escalated", "resolved"}),
    "open": frozenset({"pending", "escalated", "resolved"}),
    "pending": frozenset({"open", "escalated", "resolved"}),
    "escalated": frozenset({"open", "resolved"}),
    "resolved": frozenset({"open", "closed"}),
    "closed": frozenset(),
}
_ESCALATION: dict[EscalationState, frozenset[EscalationState]] = {
    "open": frozenset({"accepted", "returned"}),
    "accepted": frozenset({"resolved", "returned"}),
    "resolved": frozenset(),
    "returned": frozenset(),
}


def _refuse(what: str, before: str, after: str) -> ProblemError:
    return ProblemError("invalid_transition", detail=f"{what} cannot go from {before} to {after}.")


def check_ticket(before: TicketStatus, after: TicketStatus) -> None:
    if after not in _TICKET[before]:
        raise _refuse("A ticket", before, after)


def check_manual_status(before: TicketStatus, after: TicketStatus) -> None:
    """Some changes belong to an action of their own: escalating, an escalation manager finishing or
    returning the ticket, and an agency reply reopening it."""
    if after == "escalated" or before == "escalated" or (before, after) == ("resolved", "open"):
        raise _refuse("A status change", before, after)
    check_ticket(before, after)


def check_escalation(before: EscalationState, after: EscalationState) -> None:
    if after not in _ESCALATION[before]:
        raise _refuse("An escalation", before, after)
