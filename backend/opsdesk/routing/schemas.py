"""Routing DTOs (contract §8.3)."""

from pydantic import BaseModel, ConfigDict, Field

from opsdesk.core.tenancy import Region
from opsdesk.core.time import UtcDatetime
from opsdesk.core.types import ActorRef
from opsdesk.sla.public import Priority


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
