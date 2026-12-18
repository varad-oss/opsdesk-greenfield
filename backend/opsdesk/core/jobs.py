"""Background job declarations (contract §8.11). The Postgres runner arrives with M2-05."""

from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel, ConfigDict


class JobSpec(BaseModel):
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    kind: str
    handler: Callable[[dict[str, Any]], Awaitable[None]]
    max_attempts: int = 5
    backoff_s: int = 10


_registry: dict[str, JobSpec] = {}


def register_jobs(specs: list[JobSpec]) -> None:
    for spec in specs:
        known = _registry.get(spec.kind)
        if known is not None and known != spec:
            raise ValueError(f"two handlers registered for job kind {spec.kind!r}")
        _registry[spec.kind] = spec


def get_job(kind: str) -> JobSpec:
    return _registry[kind]


async def run_job_loop() -> None:
    """Stub: there is no job table yet, so there is nothing to poll."""
