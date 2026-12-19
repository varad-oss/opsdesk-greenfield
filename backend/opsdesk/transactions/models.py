"""Persistence for the transactions schema."""

from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column

from opsdesk.core.db import AgencyScoped, Base, Timestamps


class QuoteRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "quote"
    __table_args__ = (
        sa.Index(None, "agency_id", "created_at"),
        sa.Index(None, "booking_ref"),
        {"schema": "transactions"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    booking_ref: Mapped[str] = mapped_column(sa.String())
    quote_hash: Mapped[str] = mapped_column(sa.String(), unique=True)
    valid_until: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    details: Mapped[Any] = mapped_column(postgresql.JSONB())


class OperationRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "operation"
    __table_args__ = (
        sa.Index(None, "agency_id", "created_at"),
        sa.Index(None, "booking_ref"),
        {"schema": "transactions"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    booking_ref: Mapped[str] = mapped_column(sa.String())
    quote_id: Mapped[str] = mapped_column(sa.String(), unique=True)
    ticket_id: Mapped[str | None] = mapped_column(sa.String())
    session_id: Mapped[str | None] = mapped_column(sa.String())
    state: Mapped[str] = mapped_column(sa.String())
    details: Mapped[Any] = mapped_column(postgresql.JSONB())


class OperationAttemptRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "operation_attempt"
    __table_args__ = (
        sa.UniqueConstraint("operation_id", "idempotency_key"),
        sa.Index(None, "agency_id", "created_at"),
        sa.Index(None, "operation_id"),
        {"schema": "transactions"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    operation_id: Mapped[str] = mapped_column(sa.String())
    idempotency_key: Mapped[str] = mapped_column(sa.String())
    status: Mapped[str] = mapped_column(sa.String())
    details: Mapped[Any] = mapped_column(postgresql.JSONB())


class ConsentRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "consent"
    __table_args__ = (
        sa.Index(None, "agency_id", "created_at"),
        sa.Index(None, "operation_id"),
        {"schema": "transactions"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    operation_id: Mapped[str] = mapped_column(sa.String())
    quote_hash: Mapped[str] = mapped_column(sa.String())
    decision: Mapped[str] = mapped_column(sa.String())
    details: Mapped[Any] = mapped_column(postgresql.JSONB())


class ApprovalRequestRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "approval_request"
    __table_args__ = (
        sa.Index(None, "agency_id", "created_at"),
        sa.Index(None, "operation_id"),
        {"schema": "transactions"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    operation_id: Mapped[str] = mapped_column(sa.String())
    state: Mapped[str] = mapped_column(sa.String())
    details: Mapped[Any] = mapped_column(postgresql.JSONB())
