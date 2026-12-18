"""SQLAlchemy models for the platform schema."""

from datetime import datetime
from typing import Any

from sqlalchemy import Index, text
from sqlalchemy.orm import Mapped, mapped_column

from opsdesk.core.db import Base


class OutboxEvent(Base):
    """Written by core.events.publish in the caller's transaction; read only by the relay."""

    __tablename__ = "outbox_event"
    __table_args__ = (
        Index("ix_outbox_event_undelivered", "time", postgresql_where=text("delivered_at IS NULL")),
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
    delivered_at: Mapped[datetime | None]
