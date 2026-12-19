"""Test-only, context-local provider fault injection. No request flag can activate this."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Literal

from opsdesk.core.config import get_settings
from opsdesk.core.errors import ProblemError

Failure = Literal["upstream_unavailable", "upstream_rejected"]
_failures: ContextVar[list[Failure] | None] = ContextVar("booking_failures", default=None)


@contextmanager
def fail_once(code: Failure) -> Iterator[None]:
    if get_settings().env != "test":
        raise RuntimeError("Fault injection is only available in tests.")
    token = _failures.set([code])
    try:
        yield
    finally:
        _failures.reset(token)


def next_failure() -> ProblemError | None:
    failures = _failures.get()
    if get_settings().env == "test" and failures:
        return ProblemError(failures.pop())
    return None
