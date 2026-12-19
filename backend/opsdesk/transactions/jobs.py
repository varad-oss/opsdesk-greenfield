"""Deliver a committed submission once the synthetic hotel has finished processing it."""

from typing import Any

from opsdesk.core.jobs import JobSpec
from opsdesk.transactions.execution import confirm


async def confirm_booking(payload: dict[str, Any]) -> None:
    await confirm(payload["operation_id"])


JOBS = [JobSpec(kind="transactions.confirm", handler=confirm_booking)]
