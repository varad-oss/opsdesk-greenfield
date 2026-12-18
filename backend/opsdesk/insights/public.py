"""Facade other modules may import: the insights DTOs (contract §8.4)."""

from typing import Literal

from pydantic import BaseModel

from opsdesk.core.time import UtcDatetime
from opsdesk.core.types import ActorRef


class ProductLink(BaseModel):
    theme_id: str
    system: Literal["jira", "github", "url"]
    key_or_url: str
    created_by: ActorRef
    created_at: UtcDatetime


class Theme(BaseModel):
    id: str
    label: str
    description: str
    created_by: Literal["ai", "human"]
    ticket_count_7d: int
    trend: Literal["up", "flat", "down"]
    sample_ticket_ids: list[str]
    product_link: ProductLink | None = None
