"""Idempotency-Key middleware (contract §9).

A signed-in user's write with an Idempotency-Key runs once. A retry with the same key, route and body within 24 h gets
the stored answer, marked "Idempotency-Replayed: true". The same key with another body is refused.

Only successful answers are stored: after an error the same key may be tried again. If the process dies between the
endpoint's commit and storing the answer, a retry runs the endpoint again, so endpoints that must never act twice
also need their own guard inside their transaction (as in cases.service.once).
"""

import asyncio
import hashlib
import time
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import structlog
from sqlalchemy import DateTime, Integer, LargeBinary, Row, String, and_, column, delete, or_, select, table, update
from sqlalchemy.dialects.postgresql import insert
from starlette.datastructures import Headers
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from opsdesk.core import db
from opsdesk.core.errors import ProblemError, problem_response
from opsdesk.core.security import decode_access_token
from opsdesk.core.time import now

log = structlog.get_logger(__name__)

KEEP = timedelta(hours=24)
LEASE = timedelta(minutes=1)  # a request without an answer after this time is taken for crashed
WAIT_S = 10.0  # how long a retry waits for the first request to finish
MAX_BODY = 12 * 1024 * 1024
MAX_KEY = 200  # longer keys go to the endpoint, which refuses them
METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# Core uses the table without importing the platform module that owns it.
_record = table(
    "idempotency_record",
    column("actor", String),
    column("route", String),
    column("key", String),
    column("fingerprint", String),
    column("token", String),
    column("locked_until", DateTime(timezone=True)),
    column("status", Integer),
    column("content_type", String),
    column("body", LargeBinary),
    column("expires_at", DateTime(timezone=True)),
    schema="platform",
)


@dataclass(frozen=True)
class _Request:
    actor: str
    route: str
    key: str
    fingerprint: str = ""
    token: str = ""

    @property
    def mine(self) -> list[Any]:
        c = _record.c
        return [c.actor == self.actor, c.route == self.route, c.key == self.key]


def _identify(scope: Scope) -> tuple[str, str, str] | None:
    """Who, where and which key; None when the request is not ours to handle."""
    if scope["type"] != "http" or scope["method"] not in METHODS:
        return None
    headers = Headers(scope=scope)
    key = headers.get("idempotency-key", "")
    kind, _, token = headers.get("authorization", "").partition(" ")
    if not 0 < len(key) <= MAX_KEY or kind.lower() != "bearer":
        return None
    try:
        principal = decode_access_token(token.strip())
    except ProblemError:
        return None  # the endpoint answers 401
    return str(principal.user_id), f"{scope['method']} {scope['path']}", key


async def _read_body(receive: Receive) -> bytes | None:
    """None when the client has gone."""
    body = bytearray()
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            return None
        body += message.get("body", b"")
        if len(body) > MAX_BODY:
            raise ProblemError("validation_failed", detail="The body is too large for a request with Idempotency-Key.")
        if not message.get("more_body", False):
            return bytes(body)


async def _reserve(request: _Request) -> Row[Any] | None:
    """The stored answer, or None when this request is the first and should run."""
    c = _record.c
    give_up_at = time.monotonic() + WAIT_S
    while True:
        at = now()
        values = {
            "fingerprint": request.fingerprint,
            "token": request.token,
            "locked_until": at + LEASE,
            "status": None,
            "content_type": None,
            "body": None,
            "expires_at": at + KEEP,
        }
        reserve = (
            insert(_record)
            .values(actor=request.actor, route=request.route, key=request.key, **values)
            .on_conflict_do_update(
                index_elements=["actor", "route", "key"],
                set_=values,
                where=or_(c.expires_at <= at, and_(c.status.is_(None), c.locked_until <= at)),
            )
            .returning(c.token)
        )
        async with db.session() as session:
            if (await session.execute(reserve)).scalar_one_or_none() is not None:
                return None
            row = (await session.execute(select(_record).where(*request.mine))).one_or_none()
        if row is not None:
            if row.fingerprint != request.fingerprint:
                raise ProblemError("idempotency_key_reused")
            if row.status is not None:
                return row
            if time.monotonic() > give_up_at:
                raise ProblemError(
                    "conflict", detail="The first request with this key is still running. Try again in a moment."
                )
        await asyncio.sleep(0.05)


async def _store(request: _Request, status: int, content_type: str | None, body: bytes) -> None:
    answer = update(_record).where(*request.mine, _record.c.token == request.token)
    async with db.session() as session:
        await session.execute(answer.values(status=status, content_type=content_type, body=body))


async def _release(request: _Request) -> None:
    async with db.session() as session:
        await session.execute(delete(_record).where(*request.mine, _record.c.token == request.token))


async def purge_expired() -> None:
    async with db.session() as session:
        await session.execute(delete(_record).where(_record.c.expires_at <= now()))


class IdempotencyMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        identity = _identify(scope)
        if identity is None:
            await self.app(scope, receive, send)
            return
        try:
            body = await _read_body(receive)
            if body is None:
                return
            fingerprint = hashlib.sha256(scope.get("query_string", b"") + b"\n" + body).hexdigest()
            request = _Request(*identity, fingerprint, uuid.uuid4().hex)
            stored = await _reserve(request)
        except ProblemError as error:
            await problem_response(error, scope["path"])(scope, receive, send)
            return
        if stored is not None:
            headers = {"Idempotency-Replayed": "true"}
            if stored.content_type:
                headers["Content-Type"] = stored.content_type
            await Response(stored.body, stored.status, headers)(scope, receive, send)
            return
        await self._run(request, body, scope, receive, send)

    async def _run(self, request: _Request, body: bytes, scope: Scope, receive: Receive, send: Send) -> None:
        pending: list[Message] = [{"type": "http.request", "body": body, "more_body": False}]
        answer: list[Message] = []

        async def replay_body() -> Message:
            return pending.pop() if pending else await receive()

        async def hold(message: Message) -> None:
            answer.append(message)

        try:
            await self.app(scope, replay_body, hold)
        except Exception:
            await _release(request)
            raise
        start = answer[0]
        try:
            if start["status"] < 400:
                content = b"".join(m.get("body", b"") for m in answer[1:])
                await _store(request, start["status"], Headers(raw=start["headers"]).get("content-type"), content)
            else:
                await _release(request)
        except Exception:  # the write has happened; its answer matters more than a later replay
            log.exception("idempotency_store_failed", route=request.route)
        for message in answer:
            await send(message)
