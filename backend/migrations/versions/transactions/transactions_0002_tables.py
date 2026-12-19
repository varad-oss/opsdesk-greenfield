"""Create the transactions tables and access policies."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from opsdesk.core.migrations import enable_agency_rls, make_append_only

revision = "transactions_0002"
down_revision = "transactions_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "quote",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("booking_ref", sa.String(), nullable=False),
        sa.Column("quote_hash", sa.String(), unique=True, nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="transactions",
    )
    op.create_index("ix_quote_agency_id_created_at", "quote", ["agency_id", "created_at"], schema="transactions")
    op.create_index("ix_quote_booking_ref", "quote", ["booking_ref"], schema="transactions")
    enable_agency_rls("transactions", "quote")
    op.create_table(
        "operation",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("booking_ref", sa.String(), nullable=False),
        sa.Column("quote_id", sa.String(), unique=True, nullable=False),
        sa.Column("ticket_id", sa.String()),
        sa.Column("session_id", sa.String()),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="transactions",
    )
    op.create_index(
        "ix_operation_agency_id_created_at", "operation", ["agency_id", "created_at"], schema="transactions"
    )
    op.create_index("ix_operation_booking_ref", "operation", ["booking_ref"], schema="transactions")
    enable_agency_rls("transactions", "operation")
    op.create_table(
        "operation_attempt",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("operation_id", sa.String(), nullable=False),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("operation_id", "idempotency_key"),
        schema="transactions",
    )
    op.create_index(
        "ix_operation_attempt_agency_id_created_at",
        "operation_attempt",
        ["agency_id", "created_at"],
        schema="transactions",
    )
    op.create_index("ix_operation_attempt_operation_id", "operation_attempt", ["operation_id"], schema="transactions")
    enable_agency_rls("transactions", "operation_attempt")
    op.create_table(
        "consent",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("operation_id", sa.String(), nullable=False),
        sa.Column("quote_hash", sa.String(), nullable=False),
        sa.Column("decision", sa.String(), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="transactions",
    )
    op.create_index("ix_consent_agency_id_created_at", "consent", ["agency_id", "created_at"], schema="transactions")
    op.create_index("ix_consent_operation_id", "consent", ["operation_id"], schema="transactions")
    enable_agency_rls("transactions", "consent")
    make_append_only("transactions", "consent")
    op.create_table(
        "approval_request",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("operation_id", sa.String(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="transactions",
    )
    op.create_index(
        "ix_approval_request_agency_id_created_at",
        "approval_request",
        ["agency_id", "created_at"],
        schema="transactions",
    )
    op.create_index("ix_approval_request_operation_id", "approval_request", ["operation_id"], schema="transactions")
    enable_agency_rls("transactions", "approval_request")


def downgrade() -> None:
    op.drop_table("approval_request", schema="transactions")
    op.drop_table("consent", schema="transactions")
    op.drop_table("operation_attempt", schema="transactions")
    op.drop_table("operation", schema="transactions")
    op.drop_table("quote", schema="transactions")
