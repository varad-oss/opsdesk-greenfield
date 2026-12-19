"""HTTP routes, mounted under /api/v1 (contract §9.1)."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query
from sse_starlette import EventSourceResponse

from opsdesk.core.deps import CurrentPrincipal, require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES
from opsdesk.core.pagination import Page, PageParams
from opsdesk.core.tenancy import Principal
from opsdesk.core.time import UtcDatetime
from opsdesk.platform import public, stream
from opsdesk.platform.public import AuditEvent, Notification

router = APIRouter(tags=["platform"], responses=PROBLEM_RESPONSES)


class AuditQuery(PageParams):
    entity_type: str | None = None
    entity_id: str | None = None
    actor_id: str | None = None
    since: UtcDatetime | None = None


async def _messages(principal: Principal, last_event_id: str | None) -> AsyncIterator[dict[str, str]]:
    async for event in stream.follow(principal, last_event_id):
        yield {"id": event.id, "event": event.type, "data": event.model_dump_json()}


@router.get(
    "/events/stream",
    response_class=EventSourceResponse,
    responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
)
async def event_stream(
    principal: CurrentPrincipal, last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None
) -> EventSourceResponse:
    """Server-sent EventEnvelope objects, named by event type. Staff receive every event, agencies those about their
    own tickets and bookings. Only the person a notification is for hears of it. Reconnect with Last-Event-ID to
    receive what was missed; an event can arrive twice."""
    return EventSourceResponse(_messages(principal, last_event_id))


@router.get("/audit")
async def audit_log(
    _: Annotated[Principal, Depends(require_roles("ops_lead", "admin"))], query: Annotated[AuditQuery, Query()]
) -> Page[AuditEvent]:
    return await public.audit_page(query.entity_type, query.entity_id, query.actor_id, query.since, query)


@router.get("/notifications")
async def notifications(principal: CurrentPrincipal, page: Annotated[PageParams, Query()]) -> Page[Notification]:
    return await public.notification_page(principal.user_id, page)


@router.post("/notifications/{notification_id}/read")
async def mark_read(principal: CurrentPrincipal, notification_id: str) -> Notification:
    return await public.mark_read(notification_id, principal.user_id)
