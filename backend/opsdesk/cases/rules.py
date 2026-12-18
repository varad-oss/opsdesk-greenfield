"""Small rules shared by the service and by FakeCases."""

from datetime import timedelta

from opsdesk.core.tenancy import Principal, Region

REOPEN_WINDOW = timedelta(days=7)
LINK_WINDOW = timedelta(days=30)
# What an agency sees of a timeline, always without the data, which can hold internal reasons.
AGENCY_TIMELINE = frozenset({"ticket.created", "ticket.status_changed", "message.public", "operation.state_changed"})
MESSAGE_LABELS = {"public": "Public reply", "internal": "Internal note", "system": "System message"}


def triage_queue(region: Region | str | None) -> str:
    return f"desk:{region}" if region else "triage"


def can_operate(principal: Principal) -> bool:
    """Staff and jobs, or the assistant working on one of its own agency's tickets (hand-off, status)."""
    if principal.role == "system" or principal.is_staff:
        return True
    return principal.role == "agency_user" and principal.acting_as == "ai_agent"
