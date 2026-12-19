"""Background jobs (contract §8.11)."""

from typing import Any

from opsdesk.core.jobs import JobSpec
from opsdesk.insights.service import recompute


async def _recompute(_: dict[str, Any]) -> None:
    await recompute()


# By itself every 15 minutes, and at once through POST /insights/recompute.
JOBS: list[JobSpec] = [JobSpec(kind="insights.recompute", handler=_recompute, every_s=900)]
