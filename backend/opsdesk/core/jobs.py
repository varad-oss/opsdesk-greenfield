"""Background jobs (contract §8.11), run from the Postgres table platform.job.

Add one with platform.public.enqueue_job(). A handler runs as the system principal, inside the agency named by
payload["agency_id"] if there is one. It must be safe to run twice: after a crash the job starts again.
A JobSpec with every_s needs no enqueue_job(): it runs at that interval for as long as the app does.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

import structlog
from pydantic import BaseModel, ConfigDict
from sqlalchemy import DateTime, Integer, Row, String, and_, column, or_, select, table, update
from sqlalchemy.dialects.postgresql import JSONB

from opsdesk.core import db, events, idempotency, tenancy
from opsdesk.core.background import Poller
from opsdesk.core.time import now
from opsdesk.core.tracing import start_trace

log = structlog.get_logger(__name__)

WORKERS = 4
LEASE = timedelta(minutes=1)  # a running job whose worker has not renewed it in this time is taken for crashed
HEARTBEAT_S = 20.0


class JobSpec(BaseModel):
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    kind: str
    handler: Callable[[dict[str, Any]], Awaitable[None]]
    max_attempts: int = 5
    backoff_s: int = 10
    every_s: float | None = None  # runs by itself at this interval, in every API process, and not from the table


_registry: dict[str, JobSpec] = {}

# Core runs the jobs without importing the platform module that owns the table.
_job = table(
    "job",
    column("id", String),
    column("kind", String),
    column("payload", JSONB),
    column("state", String),
    column("attempts", Integer),
    column("run_at", DateTime(timezone=True)),
    column("locked_until", DateTime(timezone=True)),
    column("last_error", String),
    column("finished_at", DateTime(timezone=True)),
    schema="platform",
)


def register_jobs(specs: list[JobSpec]) -> None:
    for spec in specs:
        known = _registry.get(spec.kind)
        if known is not None and known != spec:
            raise ValueError(f"two handlers registered for job kind {spec.kind!r}")
        _registry[spec.kind] = spec


def has_handler(kind: str) -> bool:
    return kind in _registry


async def _claim() -> Row[Any] | None:
    c, at = _job.c, now()
    due = (
        select(c.id)
        .where(
            c.kind.in_(_registry),
            or_(and_(c.state == "queued", c.run_at <= at), and_(c.state == "running", c.locked_until <= at)),
        )
        .order_by(c.run_at, c.id)
        .limit(1)
        .with_for_update(skip_locked=True)
        .cte("due")
    )
    claim = (
        update(_job)
        .where(c.id == due.c.id)
        .values(state="running", attempts=c.attempts + 1, locked_until=at + LEASE)
        .returning(*c)
    )
    async with db.session() as session:
        return (await session.execute(claim)).one_or_none()


async def _save(row: Row[Any], **values: Any) -> None:
    """Does nothing if another worker has taken the job over."""
    mine = [_job.c.id == row.id, _job.c.attempts == row.attempts, _job.c.state == "running"]
    async with db.session() as session:
        await session.execute(update(_job).where(*mine).values(**values))


async def _heartbeat(row: Row[Any]) -> None:
    while True:
        await asyncio.sleep(HEARTBEAT_S)
        try:
            await _save(row, locked_until=now() + LEASE)
        except Exception:
            log.exception("job_heartbeat_failed", job_id=row.id)


async def run_next_job() -> bool:
    """Run one job that is due. Returns False when there was none."""
    row = await _claim()
    if row is None:
        return False
    start_trace()
    spec = _registry[row.kind]
    if row.attempts > spec.max_attempts:
        await _give_up(row, "The worker stopped before the job finished")
        return True
    heartbeat = asyncio.create_task(_heartbeat(row))
    try:
        with tenancy.use(tenancy.system_principal(row.payload.get("agency_id"))):
            await spec.handler(row.payload)
    except Exception as exc:
        log.exception("job_failed", job_id=row.id, kind=row.kind, attempt=row.attempts)
        error = f"{type(exc).__name__}: {exc}"[:500].replace("\x00", "")
        if row.attempts >= spec.max_attempts:
            await _give_up(row, error)
        else:
            wait = timedelta(seconds=spec.backoff_s * 2 ** (row.attempts - 1))
            await _save(row, state="queued", run_at=now() + wait, last_error=error)
    else:
        await _save(row, state="done", finished_at=now())
    finally:
        heartbeat.cancel()
    return True


async def _give_up(row: Row[Any], error: str) -> None:
    log.error("job_given_up", job_id=row.id, kind=row.kind, error=error)
    await _save(row, state="failed", finished_at=now(), last_error=error)


_workers = [Poller(f"job_worker_{n}", run_next_job) for n in range(WORKERS)]


def wake() -> None:
    for worker in _workers:
        worker.wake()


async def _housekeeping() -> bool:
    await idempotency.purge_expired()
    return False


def _recurring(spec: JobSpec, every_s: float) -> Poller:
    async def work() -> bool:
        start_trace()
        with tenancy.use(tenancy.system_principal()):
            await spec.handler({})
        return False

    return Poller(spec.kind, work, idle_s=every_s)


async def run_job_loop() -> None:
    """Everything that runs beside the API: the event relay, the job workers, recurring jobs and housekeeping."""
    recurring = [_recurring(spec, spec.every_s) for spec in _registry.values() if spec.every_s]
    loops = [events.relay, *_workers, *recurring, Poller("housekeeping", _housekeeping, idle_s=3600)]
    async with asyncio.TaskGroup() as group:
        for loop in loops:
            group.create_task(loop.run())
