"""Scoped read fixtures and test-only, context-local provider fault injection."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Literal

from opsdesk.core import tenancy
from opsdesk.core.config import get_settings
from opsdesk.core.errors import ProblemError, not_found
from opsdesk.transactions.schemas import Operation, OperationState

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


class FakeTransactions:
    """Serve ledger snapshots without simulating consent or executing a change."""

    def __init__(self, *operations: Operation) -> None:
        self.operations = {op.id: op.model_copy(deep=True) for op in operations}

    async def list_operations(
        self, booking_ref: str | None = None, ticket_id: str | None = None, state: OperationState | None = None
    ) -> list[Operation]:
        ctx = tenancy.current()
        if ctx.principal.role == "supplier":
            raise ProblemError("forbidden")
        return [
            op.model_copy(deep=True)
            for op in sorted(self.operations.values(), key=lambda item: item.id, reverse=True)
            if (ctx.is_staff or op.agency_id == ctx.agency_id)
            and booking_ref in (None, op.booking_ref)
            and ticket_id in (None, op.ticket_id)
            and state in (None, op.state)
        ]

    async def get(self, operation_id: str) -> Operation:
        for op in await self.list_operations():
            if op.id == operation_id:
                return op
        raise not_found("operation")
