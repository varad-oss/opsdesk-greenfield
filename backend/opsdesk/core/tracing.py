"""Trace ids and structured logging (contract §6.3)."""

import logging
import re
import uuid
from contextvars import ContextVar

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

TRACE_HEADER = "X-Trace-Id"
_trace_id: ContextVar[str] = ContextVar("opsdesk_trace_id", default="")
_ACCEPTED = re.compile(r"^[0-9A-Za-z-]{8,64}$")


def current_trace_id() -> str:
    trace_id = _trace_id.get()
    if not trace_id:
        trace_id = uuid.uuid4().hex
        _trace_id.set(trace_id)
    return trace_id


def start_trace(trace_id: str | None = None) -> None:
    """For work outside a request: continue the given trace, or begin a new one."""
    _trace_id.set(trace_id or uuid.uuid4().hex)
    structlog.contextvars.bind_contextvars(trace_id=_trace_id.get())


def configure_logging(level: int = logging.INFO) -> None:
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
    )


class TraceIdMiddleware:
    """Plain ASGI middleware, so server-sent event streams are not buffered."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = Headers(scope=scope).get(TRACE_HEADER, "")
        trace_id = incoming if _ACCEPTED.match(incoming) else uuid.uuid4().hex
        _trace_id.set(trace_id)
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(trace_id=trace_id)

        async def send_with_trace(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)[TRACE_HEADER] = trace_id
            await send(message)

        await self.app(scope, receive, send_with_trace)
