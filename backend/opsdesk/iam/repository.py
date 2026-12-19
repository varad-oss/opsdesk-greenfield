"""Queries on the iam schema. Row-level security limits every result to the current principal."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from sqlalchemy import RowMapping, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.core.time import now
from opsdesk.iam.models import AgencyRow, PresenceRow, UserRow


@dataclass(frozen=True)
class LoginRecord:
    id: str
    display_name: str
    role: str
    agency_id: str | None
    supplier_id: str | None
    region: str | None
    password_hash: str


async def login_record(session: AsyncSession, email: str) -> LoginRecord | None:
    result = await session.execute(text("SELECT * FROM iam.login_lookup(:email)"), {"email": email})
    row = result.mappings().one_or_none()
    return LoginRecord(**row) if row else None


async def agency(session: AsyncSession, agency_id: str) -> AgencyRow | None:
    return (await session.execute(select(AgencyRow).where(AgencyRow.id == agency_id))).scalar_one_or_none()


async def agencies(session: AsyncSession, after: str, limit: int) -> Sequence[AgencyRow]:
    query = select(AgencyRow).where(AgencyRow.id > after).order_by(AgencyRow.id).limit(limit)
    return (await session.execute(query)).scalars().all()


async def user(session: AsyncSession, user_id: str) -> UserRow | None:
    return (await session.execute(select(UserRow).where(UserRow.id == user_id))).scalar_one_or_none()


async def users(
    session: AsyncSession,
    roles: Collection[str] | None = None,
    region: str | None = None,
    active_only: bool = False,
    after: str = "",
    limit: int | None = None,
) -> Sequence[UserRow]:
    query = select(UserRow).where(UserRow.id > after).order_by(UserRow.id).limit(limit)
    if roles is not None:
        query = query.where(UserRow.role.in_(roles))
    if region is not None:
        query = query.where(UserRow.region == region)
    if active_only:
        query = query.where(UserRow.is_active)
    return (await session.execute(query)).scalars().all()


async def presence(session: AsyncSession, user_id: str | None = None) -> Sequence[PresenceRow]:
    query = select(PresenceRow).order_by(PresenceRow.user_id)
    if user_id is not None:
        query = query.where(PresenceRow.user_id == user_id)
    return (await session.execute(query)).scalars().all()


async def set_presence(session: AsyncSession, user_id: str, status: str) -> None:
    values = {"status": status, "updated_at": now()}
    await session.execute(
        insert(PresenceRow)
        .values(user_id=user_id, **values)
        .on_conflict_do_update(index_elements=[PresenceRow.user_id], set_=values)
    )


async def duty_roster(session: AsyncSession) -> Sequence[RowMapping]:
    return (await session.execute(text("SELECT * FROM iam.duty_roster()"))).mappings().all()
