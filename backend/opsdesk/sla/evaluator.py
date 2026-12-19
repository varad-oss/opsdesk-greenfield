"""Announces tickets that became at risk or breached (contract §10.2, §13).

The state itself is never stored: every reader works it out from the ticket. Only what was announced is kept.
"""

from sqlalchemy import or_
from sqlalchemy.dialects.postgresql import insert

from opsdesk.cases import public as cases
from opsdesk.core import db, tenancy
from opsdesk.core.events import publish
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef
from opsdesk.sla.events import TicketAtRisk, TicketBreached
from opsdesk.sla.models import ClockRow


async def announce(ticket: cases.Ticket) -> None:
    """Publishes nothing when this state was already announced for this due time."""
    sla = ticket.sla
    if sla.state not in ("at_risk", "breached") or ticket.status in ("resolved", "closed"):
        return
    due_at = sla.resolution_due_at
    assert due_at is not None
    news = {"due_at": due_at, "state": sla.state, "announced_at": now()}
    claim = (
        insert(ClockRow)
        .values(ticket_id=ticket.id, agency_id=ticket.agency_id, **news)
        .on_conflict_do_update(
            index_elements=[ClockRow.ticket_id],
            set_=news,
            where=or_(ClockRow.due_at != due_at, ClockRow.state != sla.state),
        )
        .returning(ClockRow.ticket_id)
    )
    event: TicketAtRisk | TicketBreached
    if sla.state == "at_risk":
        minutes = sla.minutes_remaining or 0
        event = TicketAtRisk(ticket_id=ticket.id, due_at=due_at, minutes_remaining=minutes, due_reason=sla.due_reason)
    else:
        event = TicketBreached(ticket_id=ticket.id, due_at=due_at)
    actor = ActorRef.from_principal(tenancy.current().principal)
    async with db.session() as session:
        if await session.scalar(claim):
            await publish(session, event.event_type, ticket.id, ticket.agency_id, actor, event)


async def evaluate_all() -> None:
    for agency_id in await cases.agencies_with_open_tickets():
        with tenancy.use(tenancy.system_principal(agency_id)):
            for ticket in await cases.at_risk():
                await announce(ticket)
