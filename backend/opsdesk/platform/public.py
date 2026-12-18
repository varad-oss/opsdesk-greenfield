"""Facade other modules may import: audit, notifications and jobs (contract §8.11, §12).

I0 stub: everything is kept in memory, and jobs are accepted but not run. M2-05 stores them in Postgres.
"""

import hashlib
import json
from collections.abc import Iterable
from datetime import datetime
from typing import Any

import structlog
from pydantic import BaseModel

from opsdesk.core import tenancy
from opsdesk.core.errors import not_found
from opsdesk.core.ids import new_id
from opsdesk.core.time import UtcDatetime, now
from opsdesk.core.types import ActorRef

log = structlog.get_logger(__name__)


class AuditEvent(BaseModel):
    id: str
    at: UtcDatetime
    actor: ActorRef
    action: str
    entity_type: str
    entity_id: str
    agency_id: str | None = None
    data: dict[str, Any]
    data_hash: str


class Notification(BaseModel):
    id: str
    user_id: str
    type: str
    title: str
    body: str
    link: str | None = None
    data: dict[str, Any]
    created_at: UtcDatetime
    read_at: UtcDatetime | None = None


_audit: list[AuditEvent] = []
_notifications: dict[str, Notification] = {}
_jobs: dict[str, str] = {}


async def audit(action: str, entity_type: str, entity_id: str, data: dict[str, Any], actor: ActorRef) -> None:
    context = tenancy.current_or_none()
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)
    _audit.append(
        AuditEvent(
            id=new_id("aud"),
            at=now(),
            actor=actor,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            agency_id=context.agency_id if context else None,
            data=data,
            data_hash=hashlib.sha256(canonical.encode()).hexdigest(),
        )
    )


async def list_audit(
    entity_type: str | None, entity_id: str | None, actor_id: str | None, since: datetime | None
) -> list[AuditEvent]:
    """Newest first."""
    return [
        e
        for e in reversed(_audit)
        if entity_type in (None, e.entity_type)
        and entity_id in (None, e.entity_id)
        and actor_id in (None, e.actor.id)
        and (since is None or e.at >= since)
    ]


async def notify(user_ids: Iterable[str], type: str, data: dict[str, Any]) -> None:
    """data may hold title, body and link for display. The title falls back to the type."""
    for user_id in user_ids:
        item = Notification(
            id=new_id("ntf"),
            user_id=user_id,
            type=type,
            title=str(data.get("title") or type),
            body=str(data.get("body") or ""),
            link=data.get("link"),
            data=data,
            created_at=now(),
        )
        _notifications[item.id] = item


async def list_notifications(user_id: str | None) -> list[Notification]:
    """Newest first."""
    return [n for n in reversed(_notifications.values()) if n.user_id == user_id]


async def mark_read(notification_id: str, user_id: str | None) -> Notification:
    item = _notifications.get(notification_id)
    if item is None or item.user_id != user_id:
        raise not_found("notification")
    if item.read_at is None:
        item = _notifications[item.id] = item.model_copy(update={"read_at": now()})
    return item


async def enqueue_job(
    kind: str, payload: dict[str, Any], run_at: datetime | None = None, idempotency_key: str | None = None
) -> str:
    """Returns the job id. The same kind and key return the same job."""
    if idempotency_key and (known := _jobs.get(f"{kind}:{idempotency_key}")):
        return known
    job_id = new_id("job")
    if idempotency_key:
        _jobs[f"{kind}:{idempotency_key}"] = job_id
    log.warning("job_not_run", kind=kind, job_id=job_id, reason="the job runner arrives with M2-05")
    return job_id
