"""Persistence for the documents schema."""

from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column

from opsdesk.core.db import AgencyScoped, Base, Timestamps


class DocumentRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "document"
    __table_args__ = (
        sa.UniqueConstraint("agency_id", "sha256"),
        sa.Index(None, "agency_id", "created_at"),
        {"schema": "documents"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    uploaded_by: Mapped[str] = mapped_column(sa.String())
    filename: Mapped[str] = mapped_column(sa.String())
    mime: Mapped[str] = mapped_column(sa.String())
    size_bytes: Mapped[int] = mapped_column(sa.BigInteger())
    sha256: Mapped[str] = mapped_column(sa.String())
    status: Mapped[str] = mapped_column(sa.String())


class DocumentAnalysisRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "document_analysis"
    __table_args__ = (
        sa.Index(None, "agency_id", "created_at"),
        sa.Index(None, "document_id"),
        {"schema": "documents"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    document_id: Mapped[str] = mapped_column(sa.String())
    details: Mapped[Any] = mapped_column(postgresql.JSONB())
