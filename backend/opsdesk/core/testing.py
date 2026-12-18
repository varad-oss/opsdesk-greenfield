"""Shared pytest fixtures (contract §17). Enabled for every module by tests/conftest.py.

Tests use their own database, opsdesk_test, which is rebuilt once per run. The dev database is untouched.
"""

import os
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from importlib import import_module
from pathlib import Path

import httpx
import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi import APIRouter
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from opsdesk.core import db, time
from opsdesk.core.config import get_settings
from opsdesk.core.security import create_access_token
from opsdesk.core.tenancy import Principal, Region, Role
from opsdesk.core.tools import ToolContext

BACKEND = Path(__file__).resolve().parents[2]
# A suffix gives parallel runs their own database.
TEST_DB = "opsdesk_test" + os.environ.get("OPSDESK_TEST_DB_SUFFIX", "")
T0 = datetime(2026, 12, 18, 6, 0, tzinfo=UTC)


def _agency(user: str, name: str, agency: str) -> Principal:
    return Principal(user_id=f"usr_{user}", role="agency_user", agency_id=agency, display_name=name)


def _staff(user: str, role: Role, region: Region | None = None) -> Principal:
    return Principal(user_id=f"usr_{user}", role=role, region=region, display_name=user.capitalize())


def _supplier(user: str, name: str, supplier: str) -> Principal:
    return Principal(user_id=f"usr_{user}", role="supplier", supplier_id=supplier, display_name=name)


# Every demo user in contract §16.1, by the part of the user id after "usr_".
DEMO_PRINCIPALS: dict[str, Principal] = {
    "priya_mns": _agency("priya_mns", "Priya", "agy_mns"),
    "arjun_bnr": _agency("arjun_bnr", "Arjun", "agy_bnr"),
    "layla_flc": _agency("layla_flc", "Layla", "agy_flc"),
    "wei_mrl": _agency("wei_mrl", "Wei", "agy_mrl"),
    "anita": _staff("anita", "ops_agent", "middle_east"),
    "omar": _staff("omar", "ops_agent", "middle_east"),
    "rahul": _staff("rahul", "ops_agent", "india"),
    "mei": _staff("mei", "ops_agent", "southeast_asia"),
    "kiran": _staff("kiran", "ops_agent"),
    "esha": _staff("esha", "escalation_manager"),
    "vikram": _staff("vikram", "ops_lead"),
    "admin": _staff("admin", "admin"),
    "sup_azure": _supplier("sup_azure", "Azure Creek reservations", "sup_azure_creek"),
    "sup_lotus": _supplier("sup_lotus", "Lotus Bay reservations", "sup_lotus_bay"),
}


def auth_headers(principal: Principal) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(principal)[0]}"}


def as_user(name: str) -> dict[str, str]:
    """auth_headers for a demo user. Call it inside a test: the signing secret is set when the run starts."""
    return auth_headers(DEMO_PRINCIPALS[name])


def tool_context(principal: Principal, idempotency_key: str = "test-key") -> ToolContext:
    """A context for calling a ToolSpec handler directly."""
    return ToolContext(
        principal=principal,
        run_id="run_test01",
        step_id="stp_test01",
        idempotency_key=idempotency_key,
        trace_id="test",
        now=time.now(),
    )


def assert_module_surface(module: str) -> None:
    """Every module exposes the files in contract §1.2 with the agreed names."""

    def attribute(file: str, name: str) -> object:
        return getattr(import_module(f"opsdesk.{module}.{file}"), name)

    import_module(f"opsdesk.{module}.public")
    import_module(f"opsdesk.{module}.models")
    router = attribute("api", "router")
    assert isinstance(router, APIRouter)
    assert router.tags == [module]
    assert isinstance(attribute("tools", "TOOLS"), list)
    assert isinstance(attribute("events", "EVENTS"), list)
    assert isinstance(attribute("jobs", "JOBS"), list)
    assert callable(attribute("seed", "seed"))


@pytest.fixture(scope="session", autouse=True)
def _test_settings() -> Iterator[None]:
    """Point settings at the test database without connecting to it."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("OPSDESK_ENV", "test")
        patch.setenv("OPSDESK_MODEL_PROVIDER", "scripted")
        patch.setenv("OPSDESK_EMBEDDINGS", "hash")
        patch.setenv("OPSDESK_JWT_SECRET", "tests-only-secret-of-at-least-32-characters")
        get_settings.cache_clear()
        settings = get_settings()
        for name, url in (
            ("OPSDESK_DATABASE_URL", settings.database_url),
            ("OPSDESK_DATABASE_ADMIN_URL", settings.database_admin_url),
        ):
            patch.setenv(name, make_url(url).set(database=TEST_DB).render_as_string(hide_password=False))
        get_settings.cache_clear()
        yield
    get_settings.cache_clear()


@pytest.fixture(scope="session")
def migrated_db(_test_settings: None) -> Iterator[None]:
    """A fresh database at the latest migration of every branch."""
    server = make_url(get_settings().database_admin_url).set(drivername="postgresql", database="postgres")
    with psycopg.connect(server.render_as_string(hide_password=False), autocommit=True) as connection:
        connection.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        connection.execute(f"CREATE DATABASE {TEST_DB}")
    command.upgrade(Config(str(BACKEND / "alembic.ini")), "heads")
    yield


@pytest.fixture
async def session(migrated_db: None) -> AsyncIterator[AsyncSession]:
    """A session as the app role, rolled back after the test. RLS applies: set the principal with
    tenancy.use(...) and then call core.db.apply_tenant_settings(session)."""
    engine = db.get_engine()
    async with AsyncSession(engine, expire_on_commit=False) as test_session:
        await db.apply_tenant_settings(test_session)
        yield test_session
        await test_session.rollback()


@pytest.fixture
async def owner_session(migrated_db: None) -> AsyncIterator[AsyncSession]:
    """A session as the owner role, which bypasses RLS. For arranging data only; rolled back."""
    engine = create_async_engine(get_settings().database_admin_url, poolclass=NullPool)
    async with AsyncSession(engine, expire_on_commit=False) as test_session:
        yield test_session
        await test_session.rollback()
    await engine.dispose()


@pytest.fixture
async def api(migrated_db: None) -> AsyncIterator[httpx.AsyncClient]:
    """An unauthenticated client; pass headers=auth_headers(DEMO_PRINCIPALS["priya_mns"])."""
    create_app = import_module("opsdesk.main").create_app
    transport = httpx.ASGITransport(app=create_app(), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test/api/v1") as client:
        yield client
    await db.dispose_engine()


@pytest.fixture
def frozen_clock() -> Iterator[datetime]:
    with time.frozen(T0):
        yield T0
