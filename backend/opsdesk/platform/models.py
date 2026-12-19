"""SQLAlchemy models for the platform schema.

OutboxEvent, Job and IdempotencyRecord are used by core through table definitions of its own (core.events, core.jobs,
core.idempotency). They hold rows of every agency and have no row-level security: no endpoint may read them directly.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import Index, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from opsdesk.core.db import Base


class OutboxEvent(Base):
    """Written by core.events.publish in the caller's transaction, then delivered by the relay."""

    __tablename__ = "outbox_event"
    __table_args__ = (
        Index(
            "ix_outbox_event_undelivered",
            "time",
            postgresql_where=text("delivered_at IS NULL AND failed_at IS NULL"),
        ),
        Index("ix_outbox_event_relayed_at", "relayed_at"),
        {"schema": "platform"},
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    type: Mapped[str]
    schema_version: Mapped[int]
    source: Mapped[str]
    subject: Mapped[str]
    agency_id: Mapped[str | None]
    actor: Mapped[dict[str, Any]]
    time: Mapped[datetime]
    trace_id: Mapped[str | None]
    data: Mapped[dict[str, Any]]
    relayed_at: Mapped[datetime | None]  # when live streams got it
    attempts: Mapped[int] = mapped_column(server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(server_default=func.now())
    handled_by: Mapped[list[str]] = mapped_column(server_default="[]")
    last_error: Mapped[str | None]
    delivered_at: Mapped[datetime | None]  # every handler is done
    failed_at: Mapped[datetime | None]  # given up


class Job(Base):
    __tablename__ = "job"
    __table_args__ = (
        UniqueConstraint("kind", "idempotency_key"),
        Index("ix_job_unfinished", "run_at", postgresql_where=text("state IN ('queued', 'running')")),
        {"schema": "platform"},
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str]
    payload: Mapped[dict[str, Any]]
    state: Mapped[str]  # queued, running, done, failed
    attempts: Mapped[int]
    run_at: Mapped[datetime]
    locked_until: Mapped[datetime | None]
    idempotency_key: Mapped[str | None]
    last_error: Mapped[str | None]
    created_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_record"
    __table_args__ = (Index("ix_idempotency_record_expires_at", "expires_at"), {"schema": "platform"})

    actor: Mapped[str] = mapped_column(primary_key=True)
    route: Mapped[str] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(primary_key=True)
    fingerprint: Mapped[str]
    token: Mapped[str]
    locked_until: Mapped[datetime]
    status: Mapped[int | None]  # empty while the first request runs
    content_type: Mapped[str | None]
    body: Mapped[bytes | None]
    expires_at: Mapped[datetime]


class AuditRow(Base):
    """Append-only: the app role may not update or delete. Only staff can read it."""

    __tablename__ = "audit_event"
    __table_args__ = (
        Index("ix_audit_event_at_id", "at", "id"),
        Index("ix_audit_event_entity", "entity_type", "entity_id"),
        Index("ix_audit_event_agency_id_at", "agency_id", "at"),
        {"schema": "platform"},
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    at: Mapped[datetime]
    actor: Mapped[dict[str, Any]]
    action: Mapped[str]
    entity_type: Mapped[str]
    entity_id: Mapped[str]
    agency_id: Mapped[str | None]
    data: Mapped[dict[str, Any]]
    data_hash: Mapped[str]


class NotificationRow(Base):
    """Belongs to one user. Every query filters on user_id."""

    __tablename__ = "notification"
    __table_args__ = (
        Index("ix_notification_user_id_created_at", "user_id", "created_at"),
        {"schema": "platform"},
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str]
    type: Mapped[str]
    title: Mapped[str]
    body: Mapped[str]
    link: Mapped[str | None]
    data: Mapped[dict[str, Any]]
    created_at: Mapped[datetime]
    read_at: Mapped[datetime | None]
