"""SQLAlchemy models for the cases schema. Times are always set by the service, from core.time."""

from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import BigInteger, ForeignKey, Identity, Index, Sequence, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from opsdesk.core.db import AgencyScoped, Base

ticket_number_seq = Sequence("ticket_number_seq", schema="cases", metadata=Base.metadata)


class TicketColumns(AgencyScoped):
    id: Mapped[str] = mapped_column(primary_key=True)
    ticket_number: Mapped[str] = mapped_column(unique=True)
    requester_id: Mapped[str]
    title: Mapped[str]
    description: Mapped[str]
    intent_code: Mapped[str | None]
    intent_source: Mapped[str | None]
    intent_confidence: Mapped[float | None]
    priority: Mapped[str]
    status: Mapped[str]
    booking_ref: Mapped[str | None]
    booking_item_id: Mapped[str | None]
    check_in_at: Mapped[datetime | None]
    lcd_at: Mapped[datetime | None]
    lcd_local: Mapped[str | None]
    hotel_timezone: Mapped[str | None]
    region: Mapped[str | None]
    assignee_id: Mapped[str | None]
    queue: Mapped[str]
    case_group_id: Mapped[str | None]
    created_via: Mapped[str]
    created_by: Mapped[dict[str, Any]]
    escalation_id: Mapped[str | None]  # the latest one
    theme_ids: Mapped[list[str]]
    tags: Mapped[list[str]]
    due_at: Mapped[datetime]  # from sla.public.evaluate, kept here so that queues can filter and sort in SQL
    resolved_at: Mapped[datetime | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


class TicketRow(TicketColumns, Base):
    __tablename__ = "ticket"
    __table_args__ = (
        Index("ix_ticket_agency_id_created_at", "agency_id", "created_at"),
        Index("ix_ticket_created_at_id", "created_at", "id"),
        Index("ix_ticket_updated_at_id", "updated_at", "id"),
        Index("ix_ticket_booking_ref", "booking_ref"),
        Index("ix_ticket_assignee_id", "assignee_id"),
        Index("ix_ticket_unfinished_due_at", "due_at", postgresql_where=text("resolved_at IS NULL")),
        {"schema": "cases"},
    )


class ArchivedTicketRow(TicketColumns, Base):
    """Closed tickets that left the working table. Only exports read them."""

    __tablename__ = "ticket_archive"
    __table_args__ = (Index("ix_ticket_archive_created_at_id", "created_at", "id"), {"schema": "cases"})


class MessageRow(AgencyScoped, Base):
    __tablename__ = "ticket_message"
    __table_args__ = (
        Index("ix_ticket_message_ticket_id_seq", "ticket_id", "seq"),
        Index("ix_ticket_message_agency_id_created_at", "agency_id", "created_at"),
        {"schema": "cases"},
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    ticket_id: Mapped[str] = mapped_column(ForeignKey("cases.ticket.id", ondelete="CASCADE"))
    kind: Mapped[str]
    author: Mapped[dict[str, Any]]
    body: Mapped[str]
    attachment_document_ids: Mapped[list[str]]
    created_at: Mapped[datetime]


class TimelineRow(AgencyScoped, Base):
    __tablename__ = "timeline_event"
    __table_args__ = (
        Index("ix_timeline_event_ticket_id_seq", "ticket_id", "seq"),
        Index("ix_timeline_event_agency_id_at", "agency_id", "at"),
        {"schema": "cases"},
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    ticket_id: Mapped[str] = mapped_column(ForeignKey("cases.ticket.id", ondelete="CASCADE"))
    type: Mapped[str]
    actor: Mapped[dict[str, Any]]
    summary: Mapped[str]
    data: Mapped[dict[str, Any]]
    at: Mapped[datetime]


class EscalationRow(AgencyScoped, Base):
    __tablename__ = "escalation"
    __table_args__ = (
        Index("ix_escalation_ticket_id", "ticket_id"),
        Index("ix_escalation_agency_id_created_at", "agency_id", "created_at"),
        {"schema": "cases"},
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    ticket_id: Mapped[str] = mapped_column(ForeignKey("cases.ticket.id", ondelete="CASCADE"))
    from_user_id: Mapped[str]
    to_user_id: Mapped[str | None]
    reason: Mapped[str]
    state: Mapped[str]
    brief_id: Mapped[str | None]
    created_at: Mapped[datetime]


class EmbeddingRow(AgencyScoped, Base):
    __tablename__ = "ticket_embedding"
    __table_args__ = ({"schema": "cases"},)

    ticket_id: Mapped[str] = mapped_column(ForeignKey("cases.ticket.id", ondelete="CASCADE"), primary_key=True)
    model: Mapped[str]  # vectors of two models cannot be compared
    vector: Mapped[Any] = mapped_column(Vector(384))
    created_at: Mapped[datetime]


class DuplicateRow(AgencyScoped, Base):
    """A probable duplicate. Each pair has two rows, one from either side."""

    __tablename__ = "ticket_duplicate"
    __table_args__ = (Index("ix_ticket_duplicate_other_id", "other_id"), {"schema": "cases"})

    ticket_id: Mapped[str] = mapped_column(ForeignKey("cases.ticket.id", ondelete="CASCADE"), primary_key=True)
    other_id: Mapped[str] = mapped_column(ForeignKey("cases.ticket.id", ondelete="CASCADE"), primary_key=True)
    score: Mapped[float]


class RatingRow(AgencyScoped, Base):
    __tablename__ = "ticket_rating"
    __table_args__ = ({"schema": "cases"},)

    ticket_id: Mapped[str] = mapped_column(ForeignKey("cases.ticket.id", ondelete="CASCADE"), primary_key=True)
    score: Mapped[int]
    comment: Mapped[str | None]
    rated_at: Mapped[datetime]


class DoneOnceRow(Base):
    """Answers of writes that carried an idempotency key, so that a retry repeats the answer, not the write.

    The API's middleware (core.idempotency) stores answers too, but only after the commit and not for agent tools.
    This record is saved in the same transaction as the change."""

    __tablename__ = "done_once"
    __table_args__ = {"schema": "cases"}  # noqa: RUF012

    actor: Mapped[str] = mapped_column(primary_key=True)
    action: Mapped[str] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(primary_key=True)
    agency_id: Mapped[str | None]
    answer: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime]
