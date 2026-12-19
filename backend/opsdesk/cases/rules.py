"""Small rules shared by the service and by FakeCases."""

import re
from datetime import datetime, timedelta

from opsdesk.core.tenancy import Principal, Region
from opsdesk.core.time import now
from opsdesk.sla.public import Priority

REOPEN_WINDOW = timedelta(days=7)
LINK_WINDOW = timedelta(days=30)
# What an agency sees of a timeline, always without the data, which can hold internal reasons.
AGENCY_TIMELINE = frozenset({"ticket.created", "ticket.status_changed", "message.public", "operation.state_changed"})
MESSAGE_LABELS = {"public": "Public reply", "internal": "Internal note", "system": "System message"}


# These can wait even while the guest is travelling.
PAPERWORK = frozenset({"refund_status", "refund_dispute", "payment_issue", "invoice_request"})


def default_priority(check_in_at: datetime | None, intent_code: str | None) -> Priority:
    """For tickets raised without one: urgent when the stay starts within a day or has just started."""
    if check_in_at is None or intent_code in PAPERWORK:
        return "p3"
    return "p1" if timedelta(hours=-12) <= check_in_at - now() <= timedelta(hours=24) else "p3"


def theme_id(label: str) -> str:
    """The same name is always the same theme."""
    return f"thm_{re.sub(r'[^a-z0-9]+', '_', label.lower()).strip('_')}"


def triage_queue(region: Region | str | None) -> str:
    return f"desk:{region}" if region else "triage"


def can_operate(principal: Principal) -> bool:
    """Staff and jobs, or the assistant working on one of its own agency's tickets (hand-off, status)."""
    if principal.role == "system" or principal.is_staff:
        return True
    return principal.role == "agency_user" and principal.acting_as == "ai_agent"
