"""Run the global airport scan immediately on worker startup, then once a minute."""

from typing import Any

from opsdesk.core import db
from opsdesk.core.jobs import JobSpec
from opsdesk.core.time import now
from opsdesk.travel.disruptions import refresh


async def detect_disruptions(_: dict[str, Any]) -> None:
    async with db.session() as session:
        await refresh(session, now())


JOBS = [JobSpec(kind="travel.detect_disruptions", handler=detect_disruptions, every_s=60)]
