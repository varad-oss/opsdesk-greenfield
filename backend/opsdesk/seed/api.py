"""Admin-only refresh of the named demo fixtures."""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from opsdesk.core.deps import require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES
from opsdesk.core.time import UtcDatetime
from opsdesk.seed.scenarios.flagship import flagship
from opsdesk.seed.seed import load

router = APIRouter(prefix="/demo", tags=["seed"], responses=PROBLEM_RESPONSES)


class ResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: Literal["flagship"]


class ResetSummary(BaseModel):
    t0: UtcDatetime
    summary: dict[str, int]


@router.post("/reset", dependencies=[Depends(require_roles("admin"))])
async def reset(body: ResetRequest) -> ResetSummary:
    scenario = flagship()
    return ResetSummary(t0=scenario.t0, summary=await load(scenario, reset=True))
