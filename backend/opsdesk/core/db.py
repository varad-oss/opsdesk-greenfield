"""Async database access with tenant scoping (contract §5.4).

Two layers keep agencies apart: queries on AgencyScoped tables get an automatic agency filter, and
Postgres row-level security applies the same rule underneath from per-transaction settings.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, ClassVar

from sqlalchemy import DateTime, MetaData, String, event, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    ORMExecuteState,
    Session,
    mapped_column,
    with_loader_criteria,
)
from sqlalchemy.pool import NullPool

from opsdesk.core import tenancy
from opsdesk.core.config import get_settings

PUBLISHED = "opsdesk_published"  # set in session.info by events.publish

NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB,
        list[str]: JSONB,
    }


class Timestamps:
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class AgencyScoped:
    """Mix into every agency-scoped table; also enable RLS in its migration (see core.migrations)."""

    agency_id: Mapped[str] = mapped_column(String)


_engine: AsyncEngine | None = None
_sessions: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine, _sessions
    if _engine is None:
        settings = get_settings()
        if settings.env == "test":  # each test has its own event loop, so connections are not reused
            _engine = create_async_engine(settings.database_url, poolclass=NullPool)
        else:
            _engine = create_async_engine(settings.database_url, pool_pre_ping=True, pool_size=10)
        _sessions = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


async def dispose_engine() -> None:
    global _engine, _sessions
    if _engine is not None:
        await _engine.dispose()
    _engine = _sessions = None


async def apply_tenant_settings(session: AsyncSession) -> None:
    """Set the RLS variables for this transaction only. With no context, RLS matches no agency rows."""
    context = tenancy.current_or_none()
    await session.execute(
        text(
            "SELECT set_config('app.agency_id', :agency, true), set_config('app.role', :role, true), "
            "set_config('app.supplier_id', :supplier, true)"
        ),
        {
            "agency": (context.agency_id if context else None) or "",
            "role": context.principal.role if context else "",
            "supplier": (context.supplier_id if context else None) or "",
        },
    )


@asynccontextmanager
async def session() -> AsyncIterator[AsyncSession]:
    """One transaction: commits on success, rolls back on error, then wakes the event relay.

    Do not call commit() inside the block: the tenant settings last for one transaction.
    """
    get_engine()
    assert _sessions is not None
    async with _sessions() as db:
        async with db.begin():
            await apply_tenant_settings(db)
            yield db
        if db.info.pop(PUBLISHED, False):
            from opsdesk.core.events import relay

            relay.wake()


@event.listens_for(Session, "do_orm_execute")
def _scope_to_agency(state: ORMExecuteState) -> None:
    context = tenancy.current_or_none()
    if context is None or context.is_staff or context.agency_id is None:
        return
    if not (state.is_select or state.is_update or state.is_delete) or state.is_column_load:
        return
    agency_id = context.agency_id
    state.statement = state.statement.options(
        with_loader_criteria(AgencyScoped, lambda cls: cls.agency_id == agency_id, include_aliases=True)
    )
