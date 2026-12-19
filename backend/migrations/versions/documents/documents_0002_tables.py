"""Create the documents tables and access policies."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from opsdesk.core.migrations import enable_agency_rls

revision = "documents_0002"
down_revision = "documents_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("uploaded_by", sa.String(), nullable=False),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("mime", sa.String(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("agency_id", "sha256"),
        schema="documents",
    )
    op.create_index("ix_document_agency_id_created_at", "document", ["agency_id", "created_at"], schema="documents")
    enable_agency_rls("documents", "document")
    op.create_table(
        "document_analysis",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("document_id", sa.String(), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="documents",
    )
    op.create_index(
        "ix_document_analysis_agency_id_created_at",
        "document_analysis",
        ["agency_id", "created_at"],
        schema="documents",
    )
    op.create_index("ix_document_analysis_document_id", "document_analysis", ["document_id"], schema="documents")
    enable_agency_rls("documents", "document_analysis")


def downgrade() -> None:
    op.drop_table("document_analysis", schema="documents")
    op.drop_table("document", schema="documents")
