"""HTTP routes, mounted under /api/v1."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from opsdesk.cases import public as cases
from opsdesk.core.deps import require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES
from opsdesk.core.tenancy import STAFF_ROLES
from opsdesk.sla.public import POLICIES, SlaPolicy

router = APIRouter(tags=["sla"], responses=PROBLEM_RESPONSES)


class SlaSummary(BaseModel):
    """Unfinished tickets. `open` is the sum of the four states; `unassigned` counts the triage queue."""

    open: int
    breached: int
    at_risk: int
    ok: int
    paused: int
    unassigned: int


@router.get("/sla/policies")
async def policies(_: Annotated[object, Depends(require_roles(*STAFF_ROLES))]) -> list[SlaPolicy]:
    return list(POLICIES.values())


@router.get("/sla/summary")
async def summary(
    _: Annotated[object, Depends(require_roles("escalation_manager", "ops_lead", "admin"))],
) -> SlaSummary:
    """How the unfinished tickets stand against their deadlines, over every agency."""
    counts = await cases.open_counts()
    states = {state: counts.states.get(state, 0) for state in ("breached", "at_risk", "ok", "paused")}
    return SlaSummary(open=sum(counts.states.values()), unassigned=counts.in_triage, **states)
