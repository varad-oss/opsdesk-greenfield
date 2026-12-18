"""HTTP routes, mounted under /api/v1 (contract §9.1)."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from opsdesk.core.deps import require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES
from opsdesk.core.tenancy import STAFF_ROLES, Principal
from opsdesk.routing import public
from opsdesk.routing.public import RoutingDecision, RoutingHints

router = APIRouter(tags=["routing"], responses=PROBLEM_RESPONSES)


class RouteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hints: RoutingHints | None = None


@router.post("/tickets/{ticket_id}/route")
async def route(
    _: Annotated[Principal, Depends(require_roles(*STAFF_ROLES, "system"))],
    ticket_id: str,
    body: RouteRequest | None = None,
) -> RoutingDecision:
    return await public.route(ticket_id, body.hints if body else None)


@router.get("/tickets/{ticket_id}/routing")
async def routing_history(
    _: Annotated[Principal, Depends(require_roles(*STAFF_ROLES))], ticket_id: str
) -> list[RoutingDecision]:
    return await public.list_decisions(ticket_id)
