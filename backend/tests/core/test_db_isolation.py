"""Agency isolation in both layers: the automatic query filter and Postgres row-level security."""

from collections.abc import AsyncIterator

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.pool import NullPool

from opsdesk.core import db, tenancy
from opsdesk.core.config import get_settings
from opsdesk.core.db import AgencyScoped, Base
from opsdesk.core.testing import DEMO_PRINCIPALS


class Probe(AgencyScoped, Base):
    __tablename__ = "isolation_probe"
    __table_args__ = {"schema": "platform"}  # noqa: RUF012
    id: Mapped[str] = mapped_column(primary_key=True)


@pytest.fixture
async def probe(migrated_db: None) -> AsyncIterator[None]:
    rule = "core_is_staff() OR agency_id = core_current_agency()"
    engine = create_async_engine(get_settings().database_admin_url, poolclass=NullPool)
    async with engine.begin() as connection:
        for statement in (
            "CREATE TABLE platform.isolation_probe (id text PRIMARY KEY, agency_id text NOT NULL)",
            "ALTER TABLE platform.isolation_probe ENABLE ROW LEVEL SECURITY",
            f"CREATE POLICY p ON platform.isolation_probe USING ({rule}) WITH CHECK ({rule})",
            "INSERT INTO platform.isolation_probe VALUES ('a', 'agy_mns'), ('b', 'agy_bnr')",
        ):
            await connection.execute(text(statement))
    yield
    async with engine.begin() as connection:
        await connection.execute(text("DROP TABLE platform.isolation_probe"))
    await engine.dispose()
    await db.dispose_engine()


async def visible_ids(session: AsyncSession, raw: bool) -> set[str]:
    query = text("SELECT id FROM platform.isolation_probe") if raw else select(Probe.id)
    return set((await session.execute(query)).scalars())


@pytest.mark.parametrize("raw", [False, True], ids=["orm filter", "rls only"])
@pytest.mark.parametrize(
    ("who", "expected"),
    [("priya_mns", {"a"}), ("arjun_bnr", {"b"}), ("anita", {"a", "b"}), ("sup_azure", set())],
)
async def test_each_principal_sees_only_allowed_rows(probe: None, who: str, expected: set[str], raw: bool) -> None:
    with tenancy.use(DEMO_PRINCIPALS[who]):
        async with db.session() as session:
            assert await visible_ids(session, raw) == expected


async def test_without_a_tenant_context_nothing_is_visible(probe: None) -> None:
    async with db.session() as session:
        assert await visible_ids(session, raw=True) == set()


async def test_an_agency_cannot_write_rows_for_another(probe: None) -> None:
    with tenancy.use(DEMO_PRINCIPALS["priya_mns"]), pytest.raises(DBAPIError, match="row-level security"):
        async with db.session() as session:
            session.add(Probe(id="c", agency_id="agy_bnr"))


async def test_the_orm_filter_follows_the_current_principal(session: AsyncSession) -> None:
    """The filter is a cached lambda, so check that the agency is bound per execution."""
    for who in ("priya_mns", "arjun_bnr"):
        with tenancy.use(DEMO_PRINCIPALS[who]):
            statement = select(Probe.id)
            with pytest.raises(DBAPIError) as caught:  # the table does not exist here; inspect the parameters
                async with session.begin_nested():
                    await session.execute(statement)
            assert DEMO_PRINCIPALS[who].agency_id in str(caught.value)


async def test_the_app_role_cannot_bypass_rls(session: AsyncSession) -> None:
    row = (
        await session.execute(
            text("SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
        )
    ).one()
    assert tuple(row) == ("opsdesk_app", False, False)
