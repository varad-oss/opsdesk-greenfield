"""Facade other modules may import: audit, notifications and jobs (contract §8.11, §12)."""

import hashlib
import json
from collections.abc import Iterable
from datetime import datetime
from typing import Any

import structlog
from pydantic import BaseModel
from sqlalchemy import Select, literal, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from opsdesk.core import db, jobs, tenancy
from opsdesk.core.errors import FieldError, ProblemError, not_found
from opsdesk.core.events import publish
from opsdesk.core.ids import new_id
from opsdesk.core.pagination import Page, PageParams, decode_cursor, encode_cursor
from opsdesk.core.time import UtcDatetime, iso_z, now, to_utc
from opsdesk.core.types import ActorRef
from opsdesk.platform.events import NotificationCreated
from opsdesk.platform.models import AuditRow, Job, NotificationRow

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


async def audit(
    action: str,
    entity_type: str,
    entity_id: str,
    data: dict[str, Any],
    actor: ActorRef,
    session: AsyncSession | None = None,
) -> None:
    """Append to the audit log: with the caller's change when given its session, else in a transaction of its own."""
    context = tenancy.current_or_none()
    data = json.loads(json.dumps(data, default=str))  # hash exactly what is stored
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"))
    # A plain insert: people who may add a row may not read it back.
    row = insert(AuditRow).values(
        id=new_id("aud"),
        at=now(),
        actor=actor.model_dump(mode="json"),
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        agency_id=context.agency_id if context else None,
        data=data,
        data_hash=hashlib.sha256(canonical.encode()).hexdigest(),
    )
    if session is not None:
        await session.execute(row)
        return
    async with db.session() as own:
        await own.execute(row)


async def audit_page(
    entity_type: str | None, entity_id: str | None, actor_id: str | None, since: datetime | None, page: PageParams
) -> Page[AuditEvent]:
    """Newest first. Staff only: for anyone else the database returns nothing."""
    query = select(AuditRow)
    if entity_type is not None:
        query = query.where(AuditRow.entity_type == entity_type)
    if entity_id is not None:
        query = query.where(AuditRow.entity_id == entity_id)
    if actor_id is not None:
        query = query.where(AuditRow.actor["id"].astext == actor_id)
    if since is not None:
        query = query.where(AuditRow.at >= since)
    return await _newest_first(query, AuditRow.at, AuditRow.id, AuditEvent, page)


async def list_audit(
    entity_type: str | None, entity_id: str | None, actor_id: str | None, since: datetime | None
) -> list[AuditEvent]:
    """The 200 newest. Staff only."""
    return (await audit_page(entity_type, entity_id, actor_id, since, PageParams(limit=200))).items


async def notify(user_ids: Iterable[str], type: str, data: dict[str, Any], event_id: str | None = None) -> None:
    """data may hold title, body and link for display. The title falls back to the type.

    An event handler passes its event's id, so that an event delivered twice tells each person once."""
    async with db.session() as session:
        for user_id in user_ids:
            row = insert(NotificationRow).values(
                id=_notification_id(event_id, user_id, type) if event_id else new_id("ntf"),
                user_id=user_id,
                type=type,
                title=str(data.get("title") or type),
                body=str(data.get("body") or ""),
                link=data.get("link"),
                data=data,
                created_at=now(),
            )
            added = row.on_conflict_do_nothing(index_elements=["id"]).returning(NotificationRow.id)
            if notification_id := await session.scalar(added):
                event = NotificationCreated(notification_id=notification_id, user_id=user_id)
                actor = ActorRef(type="system", display_name="OpsDesk")
                await publish(session, event.event_type, notification_id, None, actor, event)


def _notification_id(event_id: str, user_id: str, type: str) -> str:
    return "ntf_" + hashlib.sha256(f"{event_id} {user_id} {type}".encode()).hexdigest()[:26]


async def notification_page(user_id: str | None, page: PageParams) -> Page[Notification]:
    """Newest first."""
    query = select(NotificationRow).where(NotificationRow.user_id == user_id)
    return await _newest_first(query, NotificationRow.created_at, NotificationRow.id, Notification, page)


async def mark_read(notification_id: str, user_id: str | None) -> Notification:
    async with db.session() as session:
        mine = [NotificationRow.id == notification_id, NotificationRow.user_id == user_id]
        row = (await session.execute(select(NotificationRow).where(*mine).with_for_update())).scalar_one_or_none()
        if row is None:
            raise not_found("notification")
        row.read_at = row.read_at or now()
        return Notification.model_validate(row, from_attributes=True)


async def enqueue_job(
    kind: str, payload: dict[str, Any], run_at: datetime | None = None, idempotency_key: str | None = None
) -> str:
    """Returns the job id. The same kind and key return the same job.

    The job is saved in a transaction of its own and can start at once, so call this after your own commit, or from
    an event handler."""
    if not jobs.has_handler(kind):
        log.warning("job_without_handler", kind=kind)  # it stays queued until a module registers the kind
    new = insert(Job).values(
        id=new_id("job"),
        kind=kind,
        payload=payload,
        state="queued",
        attempts=0,
        run_at=run_at or now(),
        idempotency_key=idempotency_key,
        created_at=now(),
    )
    async with db.session() as session:
        once = new.on_conflict_do_nothing(index_elements=["kind", "idempotency_key"]).returning(Job.id)
        job_id: str | None = await session.scalar(once)
        if job_id is None:
            same = [Job.kind == kind, Job.idempotency_key == idempotency_key]
            job_id = (await session.execute(select(Job.id).where(*same))).scalar_one()
    jobs.wake()
    return job_id


async def _newest_first[T: BaseModel](
    query: Select[Any], at: InstrumentedAttribute[datetime], id_: InstrumentedAttribute[str], dto: type[T],
    page: PageParams,
) -> Page[T]:  # fmt: skip
    if page.cursor:
        raw_at, last_id = decode_cursor(page.cursor, 2)
        try:
            last_at = to_utc(datetime.fromisoformat(raw_at))
        except (TypeError, ValueError, OverflowError) as exc:
            error = FieldError(field="query.cursor", message="Invalid cursor")
            raise ProblemError("validation_failed", errors=[error]) from exc
        query = query.where(tuple_(at, id_) < tuple_(literal(last_at), literal(str(last_id))))
    async with db.session() as session:
        rows = (await session.execute(query.order_by(at.desc(), id_.desc()).limit(page.limit + 1))).scalars().all()
    items = [dto.model_validate(row, from_attributes=True) for row in rows[: page.limit]]
    if len(rows) <= page.limit:
        return Page(items=items)
    last = rows[page.limit - 1]
    return Page(items=items, next_cursor=encode_cursor(iso_z(getattr(last, at.key)), last.id))
