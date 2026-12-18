from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.core.testing import BACKEND
from opsdesk.modules import SCHEMAS


async def test_every_module_schema_exists_and_the_app_can_use_it(session: AsyncSession) -> None:
    for schema in SCHEMAS:
        allowed = await session.execute(text("SELECT has_schema_privilege(:s, 'USAGE')"), {"s": schema})
        assert allowed.scalar_one(), schema


def test_each_schema_has_its_own_labelled_branch() -> None:
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    for schema in SCHEMAS:
        revision = script.get_revision(f"{schema}_0001")
        assert revision is not None
        assert schema in revision.branch_labels
