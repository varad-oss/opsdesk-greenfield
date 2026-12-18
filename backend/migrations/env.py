"""Alembic environment: runs as the owner role, one branch per schema directory (contract §7)."""

import asyncio
from importlib import import_module
from typing import Any

from alembic import context
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from opsdesk.core.config import get_settings
from opsdesk.core.db import Base
from opsdesk.modules import MODULES, SCHEMAS

for module in MODULES:
    import_module(f"opsdesk.{module}.models")


def include_name(name: str | None, type_: str, parent_names: Any) -> bool:
    return name in SCHEMAS if type_ == "schema" else True


def run(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        include_schemas=True,
        include_name=include_name,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def main() -> None:
    engine = create_async_engine(get_settings().database_admin_url, poolclass=NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(run)
        await connection.commit()
    await engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline mode is not supported; run against a database.")
asyncio.run(main())
