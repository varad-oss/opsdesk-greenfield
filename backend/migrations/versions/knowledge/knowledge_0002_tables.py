"""Create the knowledge tables and access policies."""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision = "knowledge_0002"
down_revision = "knowledge_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "kb_document",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_scope", sa.String()),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date()),
        sa.Column("source_label", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="knowledge",
    )
    op.create_index(
        "ix_kb_document_agency_scope_created_at", "kb_document", ["agency_scope", "created_at"], schema="knowledge"
    )
    op.execute("ALTER TABLE knowledge.kb_document ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY kb_document_read ON knowledge.kb_document FOR SELECT USING "
        "(core_is_staff() OR agency_scope IS NULL OR agency_scope = core_current_agency())"
    )
    op.create_table(
        "kb_chunk",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_scope", sa.String()),
        sa.Column("document_id", sa.String(), nullable=False),
        sa.Column("section", sa.String(), nullable=False),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column("embedding", Vector(384), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="knowledge",
    )
    op.create_index(
        "ix_kb_chunk_agency_scope_created_at", "kb_chunk", ["agency_scope", "created_at"], schema="knowledge"
    )
    op.create_index("ix_kb_chunk_document_id", "kb_chunk", ["document_id"], schema="knowledge")
    op.create_index(
        "ix_kb_chunk_embedding",
        "kb_chunk",
        ["embedding"],
        schema="knowledge",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.execute("ALTER TABLE knowledge.kb_chunk ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY kb_chunk_read ON knowledge.kb_chunk FOR SELECT USING "
        "(core_is_staff() OR agency_scope IS NULL OR agency_scope = core_current_agency())"
    )
    op.create_table(
        "policy_rule",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("code", sa.String(), unique=True, nullable=False),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("description", sa.String(), nullable=False),
        sa.Column("rule", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="knowledge",
    )


def downgrade() -> None:
    op.drop_table("policy_rule", schema="knowledge")
    op.drop_table("kb_chunk", schema="knowledge")
    op.drop_table("kb_document", schema="knowledge")
