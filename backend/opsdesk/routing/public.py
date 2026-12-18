"""Facade other modules may import: routing decisions (contract §8.3, §12).

I0 stub: one fixed agent per region. The rules engine over presence, skills and load is M2-10.
"""

from collections import defaultdict
from functools import lru_cache

from pydantic import BaseModel, ConfigDict, Field

from opsdesk.cases.public import Ticket, assign, get_ticket
from opsdesk.core import tenancy
from opsdesk.core.ids import new_id
from opsdesk.core.tenancy import Region
from opsdesk.core.time import UtcDatetime, now
from opsdesk.core.types import ActorRef
from opsdesk.sla.public import Priority

_DESKS: dict[Region, tuple[str, str, str]] = {
    "middle_east": ("Middle East desk", "usr_anita", "Anita"),
    "india": ("India desk", "usr_rahul", "Rahul"),
    "southeast_asia": ("Southeast Asia desk", "usr_mei", "Mei"),
}


class RoutingHints(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill: str | None = Field(default=None, max_length=60)
    region: Region | None = None


class RoutingFactors(BaseModel):
    region: Region | None = None
    priority: Priority
    availability: str
    time_window: str | None = None
    skill: str | None = None
    load: int | None = None


class RoutingDecision(BaseModel):
    id: str
    ticket_id: str
    assignee_id: str | None = None
    queue: str
    factors: RoutingFactors
    reason_text: str
    decided_by: ActorRef
    decided_at: UtcDatetime


@lru_cache
def _decisions() -> defaultdict[str, list[RoutingDecision]]:
    return defaultdict(list)


def _decide(ticket: Ticket, hints: RoutingHints, actor: ActorRef) -> RoutingDecision:
    region = hints.region or ticket.region
    desk = _DESKS.get(region) if region else None
    label, assignee_id, name = desk or ("Triage", None, None)
    parts = [label, ticket.priority.upper(), f"{name}, default agent" if name else "no desk for this region"]
    if hints.skill:
        parts.append(f"skill {hints.skill}")
    return RoutingDecision(
        id=new_id("rtd"),
        ticket_id=ticket.id,
        assignee_id=assignee_id,
        queue=f"desk:{region}" if desk else "triage",
        factors=RoutingFactors(region=region, priority=ticket.priority, availability="not_checked", skill=hints.skill),
        reason_text=" · ".join(parts),
        decided_by=actor,
        decided_at=now(),
    )


async def route(ticket_id: str, hints: RoutingHints | None = None, actor: ActorRef | None = None) -> RoutingDecision:
    """Decide who takes the ticket, and assign it."""
    ticket = await get_ticket(ticket_id)
    actor = actor or ActorRef.from_principal(tenancy.current().principal)
    decision = _decide(ticket, hints or RoutingHints(), actor)
    await assign(ticket_id, decision.assignee_id, decision.queue, actor, decision.id)
    _decisions()[ticket_id].append(decision)
    return decision


async def list_decisions(ticket_id: str) -> list[RoutingDecision]:
    """Oldest first."""
    await get_ticket(ticket_id)  # raises not_found when the ticket is not visible
    return list(_decisions()[ticket_id])
