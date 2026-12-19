"""Idempotency-Key replay for every endpoint (contract §9), on a small app of its own."""

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta

import httpx
import pytest
from fastapi import FastAPI, Response
from sqlalchemy import text

from opsdesk.core import db, idempotency
from opsdesk.core.deps import CurrentPrincipal
from opsdesk.core.errors import ProblemError, install_error_handlers
from opsdesk.core.testing import as_user, until
from opsdesk.core.time import frozen, now

calls: list[dict[str, object]] = []


@pytest.fixture
async def client(migrated_db: None) -> AsyncIterator[httpx.AsyncClient]:
    calls.clear()
    async with db.session() as session:
        await session.execute(text("DELETE FROM platform.idempotency_record"))
    app = FastAPI()
    install_error_handlers(app)
    app.add_middleware(idempotency.IdempotencyMiddleware)

    @app.post("/things", status_code=201)
    async def create(_: CurrentPrincipal, body: dict[str, object]) -> dict[str, object]:
        calls.append(body)
        if delay := body.get("sleep"):
            await asyncio.sleep(float(str(delay)))
        if body.get("refuse_first") and len(calls) == 1:
            raise ProblemError("conflict")
        if body.get("crash_first") and len(calls) == 1:
            raise RuntimeError("bug")
        return {"n": len(calls), "name": "Zoë"}

    @app.post("/empty", status_code=204)
    async def empty(_: CurrentPrincipal) -> Response:
        calls.append({})
        return Response(status_code=204)

    @app.get("/things")
    async def read(_: CurrentPrincipal) -> int:
        calls.append({})
        return len(calls)

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    await db.dispose_engine()


def keyed(user: str = "anita", key: str = "k1") -> dict[str, str]:
    return as_user(user) | {"Idempotency-Key": key}


async def test_a_retry_gets_the_first_answer(client: httpx.AsyncClient) -> None:
    first = await client.post("/things", json={"a": 1}, headers=keyed())
    again = await client.post("/things", json={"a": 1}, headers=keyed())
    assert (first.status_code, again.status_code) == (201, 201)
    assert again.content == first.content
    assert again.headers["content-type"] == first.headers["content-type"]
    assert again.headers["idempotency-replayed"] == "true"
    assert "idempotency-replayed" not in first.headers
    assert len(calls) == 1


async def test_an_answer_without_a_body_is_replayed(client: httpx.AsyncClient) -> None:
    assert [(await client.post("/empty", headers=keyed())).status_code for _ in range(2)] == [204, 204]
    assert len(calls) == 1


async def test_the_same_key_for_another_request_is_refused(client: httpx.AsyncClient) -> None:
    await client.post("/things", json={"a": 1}, headers=keyed())
    for url, body in (("/things", {"a": 2}), ("/things?b=1", {"a": 1})):
        other = await client.post(url, json=body, headers=keyed())
        assert (other.status_code, other.json()["code"]) == (409, "idempotency_key_reused")
    assert len(calls) == 1


async def test_keys_belong_to_one_user_and_one_route(client: httpx.AsyncClient) -> None:
    await client.post("/things", json={"a": 1}, headers=keyed("anita"))
    await client.post("/things", json={"a": 1}, headers=keyed("omar"))
    await client.post("/empty", headers=keyed("anita"))
    assert len(calls) == 3


async def test_simultaneous_retries_run_once(client: httpx.AsyncClient) -> None:
    answers = await asyncio.gather(*(client.post("/things", json={"sleep": 0.2}, headers=keyed()) for _ in range(5)))
    assert {a.content for a in answers} == {answers[0].content}
    assert len(calls) == 1


async def test_a_retry_of_a_slow_request_is_told_to_wait(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(idempotency, "WAIT_S", 0.1)
    slow = asyncio.create_task(client.post("/things", json={"sleep": 0.6}, headers=keyed()))
    await asyncio.sleep(0.2)
    early = await client.post("/things", json={"sleep": 0.6}, headers=keyed())
    assert (early.status_code, early.json()["code"]) == (409, "conflict")
    assert (await slow).status_code == 201
    assert len(calls) == 1


@pytest.mark.parametrize(("flag", "status"), [("refuse_first", 409), ("crash_first", 500)])
async def test_a_failed_request_does_not_use_up_the_key(client: httpx.AsyncClient, flag: str, status: int) -> None:
    assert (await client.post("/things", json={flag: True}, headers=keyed())).status_code == status
    assert (await client.post("/things", json={flag: True}, headers=keyed())).status_code == 201


async def test_a_request_whose_process_died_can_be_retried(client: httpx.AsyncClient) -> None:
    dead = asyncio.create_task(client.post("/things", json={"sleep": 30}, headers=keyed()))
    await until(lambda: calls)
    async with db.session() as session:  # as a crash would leave it: reserved and never answered
        held = (await session.execute(text("SELECT status FROM platform.idempotency_record"))).scalars().all()
    assert held == [None]
    with frozen(now() + idempotency.LEASE + timedelta(seconds=1)):
        retry = asyncio.create_task(client.post("/things", json={"sleep": 30}, headers=keyed()))
        await until(lambda: len(calls) >= 2)
    for task in (dead, retry):
        task.cancel()
    await asyncio.gather(dead, retry, return_exceptions=True)


async def test_answers_are_kept_for_24_hours(client: httpx.AsyncClient) -> None:
    await client.post("/things", json={}, headers=keyed())
    for hours, expected in ((23, 1), (25, 2)):
        with frozen(now() + timedelta(hours=hours)):
            await client.post("/things", json={}, headers=keyed() | as_user("anita"))
        assert len(calls) == expected
    with frozen(now() + timedelta(hours=50)):
        await idempotency.purge_expired()
    async with db.session() as session:
        left = (await session.execute(text("SELECT count(*) FROM platform.idempotency_record"))).scalar_one()
    assert left == 0


async def test_other_requests_pass_through(client: httpx.AsyncClient) -> None:
    for _ in range(2):
        assert (await client.get("/things", headers=keyed())).status_code == 200
        assert (await client.post("/things", json={}, headers=as_user("anita"))).status_code == 201
        assert (await client.post("/things", json={}, headers={"Idempotency-Key": "k"})).status_code == 401
    assert len(calls) == 4


async def test_a_huge_body_is_refused_rather_than_held_in_memory(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(idempotency, "MAX_BODY", 10)
    response = await client.post("/things", json={"a": "x" * 20}, headers=keyed())
    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
    assert calls == []
