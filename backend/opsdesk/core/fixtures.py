"""Pytest fixtures and hooks shared by every module (contract §17). Loaded by tests/conftest.py.

They live apart from opsdesk.core.testing because the server image has no pytest, and the app imports that module.
"""

import os
from collections.abc import AsyncIterator, Iterator
from datetime import datetime
from importlib import import_module

import httpx
import psycopg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from opsdesk.core import db, time
from opsdesk.core.config import get_settings
from opsdesk.core.testing import BACKEND, T0, TEST_DB


def pytest_configure() -> None:
    """Point settings at the test database, without connecting to it. This is a hook and not a fixture because some
    test modules start the app while they are imported, before any fixture runs."""
    os.environ |= {
        "OPSDESK_ENV": "test",
        "OPSDESK_MODEL_PROVIDER": "scripted",
        "OPSDESK_EMBEDDINGS": "hash",
        "OPSDESK_JWT_SECRET": "tests-only-secret-of-at-least-32-characters",
        "OPSDESK_BACKGROUND_LOOPS": "false",
    }
    get_settings.cache_clear()
    settings = get_settings()
    for name, url in (
        ("OPSDESK_DATABASE_URL", settings.database_url),
        ("OPSDESK_DATABASE_ADMIN_URL", settings.database_admin_url),
    ):
        os.environ[name] = make_url(url).set(database=TEST_DB).render_as_string(hide_password=False)
    get_settings.cache_clear()


@pytest.fixture(scope="session")
def migrated_db() -> Iterator[None]:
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
    async with db.session() as session:  # answers to an earlier test's keys
        await session.execute(text("DELETE FROM platform.idempotency_record"))
    create_app = import_module("opsdesk.main").create_app
    transport = httpx.ASGITransport(app=create_app(), raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test/api/v1") as client:
        yield client
    await db.dispose_engine()


@pytest.fixture
def frozen_clock() -> Iterator[datetime]:
    with time.frozen(T0):
        yield T0
