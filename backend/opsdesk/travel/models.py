"""Persistence for the travel schema."""

from datetime import date, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column

from opsdesk.core.db import AgencyScoped, Base, Timestamps


class BookingRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "booking"
    __table_args__ = (
        sa.Index(None, "agency_id", "created_at"),
        {"schema": "travel"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    booking_ref: Mapped[str] = mapped_column(sa.String(), unique=True)
    status: Mapped[str] = mapped_column(sa.String())
    lead_traveller: Mapped[str] = mapped_column(sa.String())
    total: Mapped[int] = mapped_column(sa.BigInteger())
    paid: Mapped[int] = mapped_column(sa.BigInteger())
    agency_notes: Mapped[str | None] = mapped_column(sa.String())
    pending_operation_id: Mapped[str | None] = mapped_column(sa.String())
    last_operation_id: Mapped[str | None] = mapped_column(sa.String())
    external_ref: Mapped[str | None] = mapped_column(sa.String())


class BookingItemRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "booking_item"
    __table_args__ = (
        sa.Index(None, "agency_id", "created_at"),
        sa.Index(None, "booking_ref"),
        {"schema": "travel"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    booking_ref: Mapped[str] = mapped_column(sa.String())
    supplier_id: Mapped[str] = mapped_column(sa.String())
    status: Mapped[str] = mapped_column(sa.String())
    check_in_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    details: Mapped[Any] = mapped_column(postgresql.JSONB())


class TravellerRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "traveller"
    __table_args__ = (
        sa.Index(None, "agency_id", "created_at"),
        sa.Index(None, "booking_ref"),
        {"schema": "travel"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    booking_ref: Mapped[str] = mapped_column(sa.String())
    full_name: Mapped[str] = mapped_column(sa.String())
    details: Mapped[Any] = mapped_column(postgresql.JSONB())


class CancellationPolicyRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "cancellation_policy"
    __table_args__ = (
        sa.Index(None, "agency_id", "created_at"),
        {"schema": "travel"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    booking_item_id: Mapped[str] = mapped_column(sa.String(), unique=True)
    version: Mapped[str] = mapped_column(sa.String())
    timezone: Mapped[str] = mapped_column(sa.String())
    tiers: Mapped[Any] = mapped_column(postgresql.JSONB())


class PaymentRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "payment"
    __table_args__ = (
        sa.Index(None, "agency_id", "created_at"),
        sa.Index(None, "booking_ref"),
        {"schema": "travel"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    booking_ref: Mapped[str] = mapped_column(sa.String())
    amount: Mapped[int] = mapped_column(sa.BigInteger())
    method: Mapped[str] = mapped_column(sa.String())
    status: Mapped[str] = mapped_column(sa.String())
    at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))


class RefundRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "refund"
    __table_args__ = (
        sa.Index(None, "agency_id", "created_at"),
        sa.Index(None, "booking_ref"),
        {"schema": "travel"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    booking_ref: Mapped[str] = mapped_column(sa.String())
    refund_ref: Mapped[str] = mapped_column(sa.String(), unique=True)
    operation_id: Mapped[str | None] = mapped_column(sa.String())
    amount: Mapped[int] = mapped_column(sa.BigInteger())
    destination: Mapped[str] = mapped_column(sa.String())
    status: Mapped[str] = mapped_column(sa.String())
    expected_by: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    history: Mapped[Any] = mapped_column(postgresql.JSONB())


class FlightStatusRow(Timestamps, Base):
    __tablename__ = "flight_status"
    __table_args__ = (
        sa.UniqueConstraint("carrier", "number", "date"),
        {"schema": "travel"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    carrier: Mapped[str] = mapped_column(sa.String())
    number: Mapped[str] = mapped_column(sa.String())
    date: Mapped[date] = mapped_column(sa.Date())
    details: Mapped[Any] = mapped_column(postgresql.JSONB())


class AdvisoryRow(Timestamps, Base):
    __tablename__ = "advisory"
    __table_args__ = ({"schema": "travel"},)
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    region: Mapped[str] = mapped_column(sa.String())
    valid_from: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    valid_to: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    details: Mapped[Any] = mapped_column(postgresql.JSONB())


class DisruptionRow(Timestamps, Base):
    __tablename__ = "disruption"
    __table_args__ = ({"schema": "travel"},)
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    kind: Mapped[str] = mapped_column(sa.String())
    active_key: Mapped[str | None] = mapped_column(sa.String(), unique=True)
    window_from: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    window_to: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True))
    details: Mapped[Any] = mapped_column(postgresql.JSONB())
