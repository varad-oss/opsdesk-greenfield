"""Facade other modules may import: the iam DTOs and functions in the contract (§8.2, §12)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from opsdesk.core import db
from opsdesk.core.errors import not_found
from opsdesk.core.tenancy import STAFF_ROLES, Region, Role
from opsdesk.core.time import UtcDatetime
from opsdesk.iam import repository

PresenceStatus = Literal["online", "away", "offline"]


class _Dto(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Agency(_Dto):
    id: str
    code: str
    name: str
    city: str
    country: str
    home_region: Region
    timezone: str


class User(_Dto):
    id: str
    email: str
    display_name: str
    role: Role
    agency_id: str | None = None
    supplier_id: str | None = None
    region: Region | None = None
    skills: list[str]
    is_active: bool


class Presence(_Dto):
    user_id: str
    status: PresenceStatus
    updated_at: UtcDatetime


class OnDuty(_Dto):
    """An ops agent, as routing sees them."""

    id: str
    display_name: str
    region: Region | None = None
    skills: list[str]
    status: PresenceStatus


async def get_agency(agency_id: str) -> Agency:
    """Raises not_found for an agency the current principal may not see."""
    async with db.session() as session:
        row = await repository.agency(session, agency_id)
    if row is None:
        raise not_found("agency")
    return Agency.model_validate(row)


async def get_user(user_id: str) -> User:
    """Raises not_found for a user the current principal may not see."""
    async with db.session() as session:
        row = await repository.user(session, user_id)
    if row is None:
        raise not_found("user")
    return User.model_validate(row)


async def list_staff(role: Role | None = None, region: Region | None = None) -> list[User]:
    """Active TBO staff. Empty unless the caller is staff."""
    roles = STAFF_ROLES if role is None else STAFF_ROLES & {role}
    async with db.session() as session:
        rows = await repository.users(session, roles=roles, region=region, active_only=True)
    return [User.model_validate(row) for row in rows]


async def list_presence() -> list[Presence]:
    """Presence of every staff member. Empty unless the caller is staff."""
    async with db.session() as session:
        return [Presence.model_validate(row) for row in await repository.presence(session)]


async def duty_roster() -> list[OnDuty]:
    """Every active ops agent with their presence, for routing. Works for any caller, so do not show it to agencies."""
    async with db.session() as session:
        return [OnDuty.model_validate(dict(row)) for row in await repository.duty_roster(session)]
