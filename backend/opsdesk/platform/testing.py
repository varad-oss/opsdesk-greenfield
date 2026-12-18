"""Test helpers for the audit log, which the app itself can neither read as an agency nor clear."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from opsdesk.core import tenancy
from opsdesk.core.config import get_settings
from opsdesk.core.testing import DEMO_PRINCIPALS
from opsdesk.platform.public import AuditEvent, list_audit


async def clear_audit_log() -> None:
    if get_settings().env != "test":
        raise RuntimeError("clear_audit_log is for the test database only")
    engine = create_async_engine(get_settings().database_admin_url, poolclass=NullPool)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE platform.audit_event"))
    await engine.dispose()


async def audit_log(entity_type: str, entity_id: str) -> list[AuditEvent]:
    """Newest first."""
    with tenancy.use(DEMO_PRINCIPALS["admin"]):
        return await list_audit(entity_type, entity_id, None, None)
