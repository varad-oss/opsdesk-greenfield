"""Persistence for the knowledge schema."""

from datetime import date
from typing import Any

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column

from opsdesk.core.db import Base, Timestamps


class KbDocumentRow(Timestamps, Base):
    __tablename__ = "kb_document"
    __table_args__ = (
        sa.Index(None, "agency_scope", "created_at"),
        {"schema": "knowledge"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    agency_scope: Mapped[str | None] = mapped_column(sa.String())
    title: Mapped[str] = mapped_column(sa.String())
    kind: Mapped[str] = mapped_column(sa.String())
    version: Mapped[str] = mapped_column(sa.String())
    effective_from: Mapped[date] = mapped_column(sa.Date())
    effective_to: Mapped[date | None] = mapped_column(sa.Date())
    source_label: Mapped[str] = mapped_column(sa.String())


class KbChunkRow(Timestamps, Base):
    __tablename__ = "kb_chunk"
    __table_args__ = (
        sa.Index(None, "agency_scope", "created_at"),
        sa.Index(None, "document_id"),
        sa.Index(
            "ix_kb_chunk_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        {"schema": "knowledge"},
    )
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    agency_scope: Mapped[str | None] = mapped_column(sa.String())
    document_id: Mapped[str] = mapped_column(sa.String())
    section: Mapped[str] = mapped_column(sa.String())
    text: Mapped[str] = mapped_column(sa.String())
    embedding: Mapped[list[float]] = mapped_column(Vector(384))


class PolicyRuleRow(Timestamps, Base):
    __tablename__ = "policy_rule"
    __table_args__ = ({"schema": "knowledge"},)
    id: Mapped[str] = mapped_column(sa.String(), primary_key=True)
    code: Mapped[str] = mapped_column(sa.String(), unique=True)
    version: Mapped[str] = mapped_column(sa.String())
    effective_from: Mapped[date] = mapped_column(sa.Date())
    description: Mapped[str] = mapped_column(sa.String())
    rule: Mapped[Any] = mapped_column(postgresql.JSONB())
