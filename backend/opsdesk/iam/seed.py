"""Writes agencies, users and presence from a scenario (contract §16.5). Safe to run again."""

from typing import Any

from sqlalchemy.dialects.postgresql import insert

from opsdesk.core.scenario import Scenario, SeedContext
from opsdesk.core.security import hash_password
from opsdesk.core.tenancy import STAFF_ROLES
from opsdesk.iam.models import AgencyRow, PresenceRow, UserRow

DEMO_PASSWORD = "opsdesk-demo"  # noqa: S105  # nosec B105 - public demo credential, contract §16.1


async def _upsert(ctx: SeedContext, model: type[Any], key: str, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    statement = insert(model).values(rows)
    changes = {column: statement.excluded[column] for column in rows[0] if column != key}
    await ctx.session.execute(statement.on_conflict_do_update(index_elements=[key], set_=changes))


async def seed(ctx: SeedContext, scenario: Scenario) -> None:
    await _upsert(ctx, AgencyRow, "id", [agency.model_dump() for agency in scenario.agencies])
    password_hash = hash_password(DEMO_PASSWORD)  # one shared demo password, so one hash
    await _upsert(
        ctx,
        UserRow,
        "id",
        [
            user.model_dump(exclude={"presence"}) | {"email": user.email.lower(), "password_hash": password_hash}
            for user in scenario.users
        ],
    )
    await _upsert(
        ctx,
        PresenceRow,
        "user_id",
        [
            {"user_id": user.id, "status": user.presence or "offline", "updated_at": ctx.now}
            for user in scenario.users
            if user.role in STAFF_ROLES
        ],
    )
