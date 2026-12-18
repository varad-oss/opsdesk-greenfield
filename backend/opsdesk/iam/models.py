"""SQLAlchemy models for the iam schema."""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from opsdesk.core.db import Base, Timestamps


class AgencyRow(Timestamps, Base):
    __tablename__ = "agency"
    __table_args__ = {"schema": "iam"}  # noqa: RUF012

    id: Mapped[str] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    city: Mapped[str]
    country: Mapped[str]
    home_region: Mapped[str]
    timezone: Mapped[str]


class UserRow(Timestamps, Base):
    """Not AgencyScoped: staff and suppliers have no agency. Row-level security does the scoping."""

    __tablename__ = "app_user"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint("(role = 'agency_user') = (agency_id IS NOT NULL)", name="agency_matches_role"),
        CheckConstraint("(role = 'supplier') = (supplier_id IS NOT NULL)", name="supplier_matches_role"),
        Index("ix_app_user_agency_id_created_at", "agency_id", "created_at"),
        {"schema": "iam"},
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    display_name: Mapped[str]
    role: Mapped[str]
    agency_id: Mapped[str | None] = mapped_column(ForeignKey("iam.agency.id"))
    supplier_id: Mapped[str | None]
    region: Mapped[str | None]
    skills: Mapped[list[str]]
    is_active: Mapped[bool]
    # The app role has no privilege to read this column; only iam.login_lookup returns it.
    password_hash: Mapped[str] = mapped_column(deferred=True, deferred_raiseload=True)


class PresenceRow(Base):
    __tablename__ = "presence"
    __table_args__ = {"schema": "iam"}  # noqa: RUF012

    user_id: Mapped[str] = mapped_column(ForeignKey("iam.app_user.id", ondelete="CASCADE"), primary_key=True)
    status: Mapped[str]
    updated_at: Mapped[datetime]
