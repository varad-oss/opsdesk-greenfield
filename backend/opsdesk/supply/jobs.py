"""Manual mode never creates or completes automatic decisions."""

from typing import Any

from opsdesk.core.config import get_settings
from opsdesk.core.jobs import JobSpec
from opsdesk.supply.waivers import automatic_decision


async def respond(payload: dict[str, Any]) -> None:
    if get_settings().supplier_autoresponder == "auto":
        await automatic_decision(payload["waiver_id"])


JOBS = [JobSpec(kind="supply.respond", handler=respond)]
