"""Persistence for the supply schema."""

from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column

from opsdesk.core.db import AgencyScoped, Base, Timestamps


class SupplierRow(Timestamps, Base):
    __tablename__ = "supplier"
    __table_args__ = ({"schema": "supply"},)
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    name: Mapped[str] = mapped_column(sa.String())
    kind: Mapped[str] = mapped_column(sa.String())
    region: Mapped[str] = mapped_column(sa.String())
    portal_enabled: Mapped[bool] = mapped_column(sa.Boolean())


class SideConversationRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "side_conversation"
    __table_args__ = (
        sa.Index(None, "agency_id", "created_at"),
        sa.Index(None, "ticket_id"),
        {"schema": "supply"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    ticket_id: Mapped[str] = mapped_column(sa.String())
    booking_ref: Mapped[str | None] = mapped_column(sa.String())
    subject: Mapped[str] = mapped_column(sa.String())
    status: Mapped[str] = mapped_column(sa.String())
    created_by: Mapped[Any] = mapped_column(postgresql.JSONB())
    last_message_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class SideParticipantRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "side_participant"
    __table_args__ = (
        sa.UniqueConstraint("side_conversation_id", "kind", "ref"),
        sa.Index(None, "agency_id", "created_at"),
        sa.Index(None, "side_conversation_id"),
        {"schema": "supply"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    side_conversation_id: Mapped[str] = mapped_column(sa.String())
    kind: Mapped[str] = mapped_column(sa.String())
    ref: Mapped[str] = mapped_column(sa.String())
    display_name: Mapped[str] = mapped_column(sa.String())
    added_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))


class SideMessageRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "side_message"
    __table_args__ = (
        sa.Index(None, "agency_id", "created_at"),
        sa.Index(None, "side_conversation_id"),
        {"schema": "supply"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    side_conversation_id: Mapped[str] = mapped_column(sa.String())
    author: Mapped[Any] = mapped_column(postgresql.JSONB())
    body: Mapped[str] = mapped_column(sa.String())
    structured: Mapped[Any | None] = mapped_column(postgresql.JSONB())


class WaiverRequestRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "waiver_request"
    __table_args__ = (
        sa.Index(None, "agency_id", "created_at"),
        sa.Index(None, "side_conversation_id"),
        {"schema": "supply"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    side_conversation_id: Mapped[str] = mapped_column(sa.String())
    booking_ref: Mapped[str] = mapped_column(sa.String())
    supplier_id: Mapped[str] = mapped_column(sa.String())
    state: Mapped[str] = mapped_column(sa.String())
    details: Mapped[Any] = mapped_column(postgresql.JSONB())


class CommandReceipt(AgencyScoped, Base):
    __tablename__ = "command_receipt"
    __table_args__ = ({"schema": "supply"},)
    command_key: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(sa.String())
    result: Mapped[Any] = mapped_column(postgresql.JSONB())
