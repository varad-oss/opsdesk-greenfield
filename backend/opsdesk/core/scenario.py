"""Demo scenario types (contract §16.5). Content is authored by M3; each module persists its own section."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.core.tenancy import Region, Role
from opsdesk.core.time import UtcDatetime


class AgencySeed(BaseModel):
    id: str
    code: str = Field(pattern=r"^[A-Z]{3}$")
    name: str
    city: str
    country: str
    home_region: Region
    timezone: str


class UserSeed(BaseModel):
    id: str
    email: str
    display_name: str
    role: Role
    agency_id: str | None = None
    supplier_id: str | None = None
    region: Region | None = None
    skills: list[str] = Field(default_factory=list)
    is_active: bool = True
    presence: Literal["online", "away", "offline"] | None = None


class Scenario(BaseModel):
    name: str
    t0: UtcDatetime
    agencies: list[AgencySeed]
    users: list[UserSeed]
    sections: dict[str, dict[str, Any]] = Field(default_factory=dict)


@dataclass(frozen=True)
class SeedContext:
    """The session connects as the owner role, which bypasses row-level security."""

    session: AsyncSession
    now: datetime
