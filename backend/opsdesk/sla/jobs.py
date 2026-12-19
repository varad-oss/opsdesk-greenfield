"""Background jobs (contract §8.11)."""

from typing import Any

from opsdesk.core.jobs import JobSpec
from opsdesk.sla.evaluator import evaluate_all


async def _evaluate(_: dict[str, Any]) -> None:
    await evaluate_all()


JOBS: list[JobSpec] = [JobSpec(kind="sla.evaluate", handler=_evaluate, every_s=60)]
