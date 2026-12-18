"""HTTP routes, mounted under /api/v1 (contract §9.1). I0 stubs; storage and live events are M2-05."""

import asyncio
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sse_starlette import EventSourceResponse

from opsdesk.core.deps import CurrentPrincipal, require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES
from opsdesk.core.pagination import Page, PageParams, paginate
from opsdesk.core.tenancy import Principal
from opsdesk.core.time import UtcDatetime
from opsdesk.platform import public
from opsdesk.platform.public import AuditEvent, Notification

router = APIRouter(tags=["platform"], responses=PROBLEM_RESPONSES)


class AuditQuery(PageParams):
    entity_type: str | None = None
    entity_id: str | None = None
    actor_id: str | None = None
    since: UtcDatetime | None = None


async def _no_events() -> AsyncIterator[dict[str, str]]:
    await asyncio.Event().wait()  # until the client disconnects; sse-starlette sends the keep-alives
    yield {}


@router.get(
    "/events/stream",
    response_class=EventSourceResponse,
    responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
)
async def event_stream(_: CurrentPrincipal) -> EventSourceResponse:
    """Server-sent EventEnvelope objects. The stub stays open and sends only keep-alive comments."""
    return EventSourceResponse(_no_events())


@router.get("/audit")
async def audit_log(
    _: Annotated[Principal, Depends(require_roles("ops_lead", "admin"))], query: Annotated[AuditQuery, Query()]
) -> Page[AuditEvent]:
    found = await public.list_audit(query.entity_type, query.entity_id, query.actor_id, query.since)
    return paginate(found, query)


@router.get("/notifications")
async def notifications(principal: CurrentPrincipal, page: Annotated[PageParams, Query()]) -> Page[Notification]:
    return paginate(await public.list_notifications(principal.user_id), page)


@router.post("/notifications/{notification_id}/read")
async def mark_read(principal: CurrentPrincipal, notification_id: str) -> Notification:
    return await public.mark_read(notification_id, principal.user_id)
