"""SQLAlchemy models for the insights schema."""

from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from opsdesk.core.db import AgencyScoped, Base

SCHEMA = {"schema": "insights"}


class ThemeRow(Base):
    __tablename__ = "theme"
    __table_args__ = SCHEMA

    id: Mapped[str] = mapped_column(primary_key=True)
    label: Mapped[str]
    description: Mapped[str]
    created_by: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class TicketThemeRow(AgencyScoped, Base):
    """What the job assigned. A ticket's other themes were chosen by people, and the job leaves those alone."""

    __tablename__ = "ticket_theme"
    __table_args__ = SCHEMA

    ticket_id: Mapped[str] = mapped_column(primary_key=True)
    theme_id: Mapped[str] = mapped_column(ForeignKey(ThemeRow.id), primary_key=True)
    confidence: Mapped[float]
    created_at: Mapped[datetime]


class ProductLinkRow(Base):
    __tablename__ = "product_link"
    __table_args__ = SCHEMA

    theme_id: Mapped[str] = mapped_column(ForeignKey(ThemeRow.id), primary_key=True)
    system: Mapped[str]
    key_or_url: Mapped[str]
    created_by: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime]
