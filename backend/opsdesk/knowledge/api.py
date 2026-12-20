"""Authenticated policy reads, with dates interpreted in UTC."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from opsdesk.core.deps import current_principal
from opsdesk.core.errors import PROBLEM_RESPONSES
from opsdesk.core.time import UtcDatetime
from opsdesk.knowledge import public
from opsdesk.knowledge.schemas import KbHit, Kind, PolicyRule

router = APIRouter(
    prefix="/knowledge", tags=["knowledge"], responses=PROBLEM_RESPONSES, dependencies=[Depends(current_principal)]
)


@router.get("/search")
async def search(
    q: Annotated[str, Query(min_length=1, max_length=500)],
    kind: Kind | None = None,
    effective_at: date | UtcDatetime | None = None,
) -> list[KbHit]:
    return await public.search(q, kind, effective_at)


@router.get("/policies/{code}")
async def policy(code: str) -> PolicyRule:
    return await public.get_rule(code)
