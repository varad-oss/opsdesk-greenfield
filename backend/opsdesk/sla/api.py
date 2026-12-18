"""HTTP routes, mounted under /api/v1."""

from typing import Annotated

from fastapi import APIRouter, Depends

from opsdesk.core.deps import require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES
from opsdesk.core.tenancy import STAFF_ROLES
from opsdesk.sla.public import POLICIES, SlaPolicy

router = APIRouter(tags=["sla"], responses=PROBLEM_RESPONSES)


@router.get("/sla/policies")
async def policies(_: Annotated[object, Depends(require_roles(*STAFF_ROLES))]) -> list[SlaPolicy]:
    return list(POLICIES.values())
