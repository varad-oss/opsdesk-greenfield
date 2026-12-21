from collections.abc import AsyncIterator

import pytest

from opsdesk.core import db

pytest_plugins = ["opsdesk.core.fixtures"]


@pytest.fixture
async def demo_world(migrated_db: None) -> AsyncIterator[None]:
    """The demo users, and only the demo tickets."""
    from opsdesk.cases.testing import reset_demo_tickets
    from opsdesk.iam import demo_users

    await demo_users.load()
    await reset_demo_tickets()
    yield
    await db.dispose_engine()
