"""Sign-in: password check, and a limit on repeated failures."""

import asyncio
from collections import defaultdict
from datetime import datetime, timedelta
from functools import lru_cache
from typing import cast

from opsdesk.core import db
from opsdesk.core.errors import ProblemError
from opsdesk.core.security import hash_password, verify_password
from opsdesk.core.tenancy import Principal, Role
from opsdesk.core.time import now
from opsdesk.iam import repository

MAX_FAILURES = 5
FAILURE_WINDOW = timedelta(minutes=5)
_MAX_TRACKED = 10_000


class FailureLimiter:
    """Counts failed sign-ins per client and email. In memory, so per process; enough for one API process."""

    def __init__(self) -> None:
        self._failures: defaultdict[tuple[str, str], list[datetime]] = defaultdict(list)

    def _recent(self, key: tuple[str, str]) -> list[datetime]:
        cutoff = now() - FAILURE_WINDOW
        return [at for at in self._failures.get(key, []) if at > cutoff]

    def check(self, key: tuple[str, str]) -> None:
        if len(self._recent(key)) >= MAX_FAILURES:
            raise ProblemError("rate_limited", detail="Too many failed sign-ins. Try again in a few minutes.")

    def failed(self, key: tuple[str, str]) -> None:
        if len(self._failures) >= _MAX_TRACKED:
            for stale in [k for k in self._failures if not self._recent(k)]:
                del self._failures[stale]
        self._failures[key] = [*self._recent(key), now()]

    def succeeded(self, key: tuple[str, str]) -> None:
        self._failures.pop(key, None)


limiter = FailureLimiter()


@lru_cache
def _unused_hash() -> str:
    return hash_password("no account has this password")


async def authenticate(email: str, password: str, client: str) -> Principal:
    key = (client, email.lower())
    limiter.check(key)
    async with db.session() as session:
        record = await repository.login_record(session, email)
    # Unknown emails cost a hash check too, so response time does not reveal which accounts exist.
    password_hash = record.password_hash if record else await asyncio.to_thread(_unused_hash)
    matches = await asyncio.to_thread(verify_password, password_hash, password)
    if record is None or not matches:
        limiter.failed(key)
        raise ProblemError("unauthenticated", detail="The email or password is not correct.")
    limiter.succeeded(key)
    return Principal(
        user_id=record.id,
        role=cast(Role, record.role),
        agency_id=record.agency_id,
        supplier_id=record.supplier_id,
        region=record.region,
        display_name=record.display_name,
    )
