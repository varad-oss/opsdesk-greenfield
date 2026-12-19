"""Who gets a ticket, and why (contract §8.3, prompt §8.4).

1. Someone online at the desk of the region: first those with a matching skill, then the lightest load.
2. Nobody online there: a specialist who belongs to no region, such as the finance desk for refunds.
3. Still nobody: a P1 ticket goes to any agent who is online; the others wait at the desk.

Desk hours are told, not enforced: whoever is online works.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, time
from zoneinfo import ZoneInfo

from opsdesk.core.tenancy import Region
from opsdesk.iam.public import PresenceStatus
from opsdesk.routing.schemas import RoutingFactors
from opsdesk.sla.public import Priority

# Our assumption, in the desk's own time. Europe and global have no desk yet.
OPENS, CLOSES = time(8), time(20)
DESKS: dict[Region, tuple[str, str]] = {
    "india": ("India desk", "Asia/Kolkata"),
    "middle_east": ("Middle East desk", "Asia/Dubai"),
    "southeast_asia": ("Southeast Asia desk", "Asia/Singapore"),
    "europe": ("Europe desk", "Europe/London"),
    "global": ("Global desk", "UTC"),
}
SKILL_FOR = {
    "cancellation": "hotel_cancellation",
    "cancellation_waiver": "waivers",
    "refund_status": "refunds",
    "refund_dispute": "refunds",
    "payment_issue": "refunds",
    "invoice_request": "refunds",
}


@dataclass(frozen=True)
class Agent:
    id: str
    name: str
    region: Region | None
    skills: frozenset[str]
    presence: PresenceStatus
    load: int


@dataclass(frozen=True)
class Choice:
    assignee_id: str | None
    queue: str
    factors: RoutingFactors
    reason_text: str


def choose(
    team: Sequence[Agent],
    at: datetime,
    *,
    region: Region | None,
    priority: Priority,
    intent_code: str | None,
    skill: str | None,
) -> Choice:
    # A hint can name a skill nobody has, so the skill of the ticket's type counts as well.
    wanted = [name for name in (skill, SKILL_FOR.get(intent_code or "")) if name]

    def match(agent: Agent) -> str | None:
        return next((name for name in wanted if name in agent.skills), None)

    online = [agent for agent in team if agent.presence == "online"]
    desk = [agent for agent in team if region and agent.region == region]
    pool = [agent for agent in desk if agent in online]
    if not pool:
        pool = [agent for agent in online if agent.region is None and match(agent)]
    if not pool and priority == "p1":
        pool = online
    best = min(pool, key=lambda agent: (match(agent) is None, agent.load, agent.id), default=None)

    label = DESKS[region][0] if region else "Triage"
    reasons = [label, priority.upper()]
    if best:
        reasons.append(f"{best.name} online")
    else:
        reasons.append("nobody online" if region else "no region or specialist to go by")
    reasons += [f"{agent.name} {agent.presence}" for agent in desk if agent.presence != "online"]
    if best and best.region and region and best.region != region:
        reasons.append(f"from the {DESKS[best.region][0]}")
    found = match(best) if best else None
    if found:
        reasons.append(f"skill {found}")
    if best:
        reasons.append(f"load {best.load}")
    window = _window(region, at) if region else None
    if window and window.startswith("closed"):
        reasons.append("outside desk hours")
    factors = RoutingFactors(
        region=region,
        priority=priority,
        availability="online" if best else "nobody_online" if region else "not_checked",
        time_window=window,
        skill=found,
        load=best.load if best else None,
    )
    queue = f"desk:{region}" if region else "triage"
    return Choice(best.id if best else None, queue, factors, " · ".join(reasons))


def _window(region: Region, at: datetime) -> str:
    timezone = DESKS[region][1]
    is_open = OPENS <= at.astimezone(ZoneInfo(timezone)).time() < CLOSES
    city = timezone.split("/")[-1]
    return f"{'open' if is_open else 'closed'}, {OPENS:%H:%M} to {CLOSES:%H:%M} in {city}"
