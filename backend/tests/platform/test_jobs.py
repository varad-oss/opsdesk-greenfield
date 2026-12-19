import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import text

from opsdesk.core import db, events, jobs, tenancy
from opsdesk.core.background import Poller
from opsdesk.core.jobs import JobSpec
from opsdesk.core.testing import until
from opsdesk.core.time import frozen, now
from opsdesk.platform.public import enqueue_job

ran: list[dict[str, Any]] = []


async def record(payload: dict[str, Any]) -> None:
    ran.append(payload | {"agency": tenancy.current().agency_id, "role": tenancy.current().principal.role})


async def fail(payload: dict[str, Any]) -> None:
    ran.append(payload)
    raise RuntimeError("no luck")


async def hang(payload: dict[str, Any]) -> None:
    ran.append(payload)
    await asyncio.sleep(60)


@pytest.fixture(autouse=True)
async def only_these_jobs(migrated_db: None, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    ran.clear()
    monkeypatch.setattr(jobs, "_registry", {})
    jobs.register_jobs(
        [
            JobSpec(kind="test.record", handler=record),
            JobSpec(kind="test.fail", handler=fail, max_attempts=3, backoff_s=10),
            JobSpec(kind="test.hang", handler=hang, max_attempts=2),
        ]
    )
    async with db.session() as session:
        await session.execute(text("DELETE FROM platform.job"))
    yield
    await db.dispose_engine()


async def job(job_id: str) -> Any:
    async with db.session() as session:
        return (await session.execute(text("SELECT * FROM platform.job WHERE id = :id"), {"id": job_id})).one()


async def test_a_job_runs_once_as_the_system_in_the_agency_it_names() -> None:
    job_id = await enqueue_job("test.record", {"agency_id": "agy_mns"})
    assert await jobs.run_next_job()
    assert not await jobs.run_next_job()
    assert ran == [{"agency_id": "agy_mns", "agency": "agy_mns", "role": "system"}]
    row = await job(job_id)
    assert (row.state, row.attempts) == ("done", 1)
    assert row.finished_at is not None


async def test_a_key_gives_one_job_even_at_the_same_moment() -> None:
    ids = await asyncio.gather(*(enqueue_job("test.record", {}, idempotency_key="k") for _ in range(5)))
    assert len(set(ids)) == 1
    assert await enqueue_job("test.record", {}) not in ids
    assert await enqueue_job("test.fail", {}, idempotency_key="k") not in ids


async def test_a_job_waits_for_its_time() -> None:
    await enqueue_job("test.record", {}, run_at=now() + timedelta(hours=1))
    assert not await jobs.run_next_job()
    with frozen(now() + timedelta(hours=2)):
        assert await jobs.run_next_job()


async def test_failures_are_retried_with_growing_waits_and_then_given_up() -> None:
    start = now()
    job_id = await enqueue_job("test.fail", {})
    for at_second, runs in ((1, 1), (9, 1), (12, 2), (25, 2), (33, 3), (9999, 3)):
        with frozen(start + timedelta(seconds=at_second)):
            await jobs.run_next_job()
        assert len(ran) == runs, at_second
    row = await job(job_id)
    assert (row.state, row.attempts) == ("failed", 3)
    assert "no luck" in row.last_error


async def test_a_job_survives_a_crash_but_not_endless_crashes() -> None:
    job_id = await enqueue_job("test.hang", {})
    for round_ in range(1, 3):
        with frozen(now() + round_ * 2 * jobs.LEASE):
            crashed = asyncio.create_task(jobs.run_next_job())
            await until(lambda n=round_: len(ran) >= n)
            assert not await jobs.run_next_job()  # nobody else takes it while it runs
        crashed.cancel()
        await asyncio.gather(crashed, return_exceptions=True)
        assert (await job(job_id)).state == "running"
    with frozen(now() + 9 * jobs.LEASE):
        await jobs.run_next_job()
    assert len(ran) == 2
    assert (await job(job_id)).state == "failed"


async def test_a_long_job_keeps_its_reservation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs, "HEARTBEAT_S", 0.02)
    job_id = await enqueue_job("test.hang", {})
    running = asyncio.create_task(jobs.run_next_job())
    await until(lambda: ran)
    before = (await job(job_id)).locked_until
    await asyncio.sleep(0.2)
    assert (await job(job_id)).locked_until > before
    running.cancel()
    await asyncio.gather(running, return_exceptions=True)


async def test_two_workers_never_run_the_same_job() -> None:
    for n in range(10):
        await enqueue_job("test.record", {"n": n})
    while any(await asyncio.gather(*(jobs.run_next_job() for _ in range(4)))):
        pass
    assert sorted(r["n"] for r in ran) == list(range(10))


async def test_a_kind_nobody_handles_yet_stays_in_the_queue() -> None:
    job_id = await enqueue_job("test.later", {})
    assert not await jobs.run_next_job()
    assert (await job(job_id)).state == "queued"


async def test_a_recurring_job_runs_by_itself_again_and_again_even_after_a_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def no_events() -> bool:
        return False

    # Stopping the real relay halfway would leave an event reserved, and a later test would receive it.
    monkeypatch.setattr(events, "relay", Poller("no_events", no_events))
    jobs.register_jobs(
        [
            JobSpec(kind="test.often", handler=record, every_s=0.01),
            JobSpec(kind="test.often_failing", handler=fail, every_s=0.01),
        ]
    )
    loops = asyncio.create_task(jobs.run_job_loop())
    try:
        await until(lambda: sum("role" in r for r in ran) >= 3 and sum("role" not in r for r in ran) >= 3)
    finally:
        loops.cancel()
        await asyncio.gather(loops, return_exceptions=True)
    assert {"agency": None, "role": "system"} in ran
