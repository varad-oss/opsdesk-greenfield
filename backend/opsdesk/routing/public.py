"""Facade other modules may import: routing decisions (contract §8.3, §12)."""

from sqlalchemy import insert, select

from opsdesk.cases import public as cases
from opsdesk.core import tenancy
from opsdesk.core.ids import new_id
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef
from opsdesk.iam.public import duty_roster
from opsdesk.routing.models import DecisionRow
from opsdesk.routing.rules import Agent, choose
from opsdesk.routing.schemas import RoutingDecision, RoutingFactors, RoutingHints

__all__ = ["RoutingDecision", "RoutingFactors", "RoutingHints", "list_decisions", "route"]


async def _team() -> list[Agent]:
    load = await cases.open_load()
    return [
        Agent(
            id=user.id,
            name=user.display_name,
            region=user.region,
            skills=frozenset(user.skills),
            presence=user.status,
            load=load.get(user.id, 0),
        )
        for user in await duty_roster()
    ]


async def route(ticket_id: str, hints: RoutingHints | None = None, actor: ActorRef | None = None) -> RoutingDecision:
    """Decide who takes the ticket, assign it, and keep the reason."""
    ticket = await cases.get_ticket(ticket_id)
    actor = actor or ActorRef.from_principal(tenancy.current().principal)
    hints = hints or RoutingHints()
    choice = choose(
        await _team(),
        now(),
        region=hints.region or ticket.region,
        priority=ticket.priority,
        intent_code=ticket.intent_code,
        skill=hints.skill,
    )
    decision = RoutingDecision(
        id=new_id("rtd"),
        ticket_id=ticket.id,
        assignee_id=choice.assignee_id,
        queue=choice.queue,
        factors=choice.factors,
        reason_text=choice.reason_text,
        decided_by=actor,
        decided_at=now(),
    )
    async with cases.transaction() as session:
        await cases.assign(ticket_id, decision.assignee_id, decision.queue, actor, decision.id)
        stored = decision.model_dump(mode="json") | {"decided_at": decision.decided_at, "agency_id": ticket.agency_id}
        await session.execute(insert(DecisionRow).values(**stored))
    return decision


async def list_decisions(ticket_id: str) -> list[RoutingDecision]:
    """Oldest first."""
    async with cases.transaction() as session:
        await cases.get_ticket(ticket_id)  # raises not_found when the ticket is not visible
        query = select(DecisionRow).where(DecisionRow.ticket_id == ticket_id).order_by(DecisionRow.seq)
        rows = (await session.execute(query)).scalars().all()
    return [RoutingDecision.model_validate(row, from_attributes=True) for row in rows]
