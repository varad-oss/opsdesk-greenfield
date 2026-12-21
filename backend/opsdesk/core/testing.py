"""Helpers for tests: demo identities, tokens and module checks. Fixtures are in opsdesk.core.fixtures.

Tests use their own database, opsdesk_test, which is rebuilt once per run. The dev database is untouched.
"""

import asyncio
import os
from collections.abc import Callable
from datetime import UTC, datetime
from importlib import import_module
from pathlib import Path

from fastapi import APIRouter

from opsdesk.core import time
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


async def until(condition: Callable[[], object], timeout_s: float = 5) -> None:
    """Wait for something another task does."""
    async with asyncio.timeout(timeout_s):
        while not condition():  # noqa: ASYNC110
            await asyncio.sleep(0.01)
