"""Text vectors of tickets, and the probable duplicates found with them."""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

from opsdesk.core.migrations import enable_agency_rls

revision = "cases_0003"
down_revision = "cases_0002"
branch_labels = None
depends_on = None


def _ticket(table: str, column: str) -> sa.ForeignKeyConstraint:
    name = f"fk_{table}_{column}"
    return sa.ForeignKeyConstraint([column], ["cases.ticket.id"], name=name, ondelete="CASCADE")


def upgrade() -> None:
    op.create_table(
        "ticket_embedding",
        sa.Column("ticket_id", sa.String(), nullable=False),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("vector", Vector(384), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("ticket_id", name="pk_ticket_embedding"),
        _ticket("ticket_embedding", "ticket_id"),
        schema="cases",
    )
    op.create_table(
        "ticket_duplicate",
        sa.Column("ticket_id", sa.String(), nullable=False),
        sa.Column("other_id", sa.String(), nullable=False),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("ticket_id", "other_id", name="pk_ticket_duplicate"),
        _ticket("ticket_duplicate", "ticket_id"),
        _ticket("ticket_duplicate", "other_id"),
        schema="cases",
    )
    op.create_index("ix_ticket_duplicate_other_id", "ticket_duplicate", ["other_id"], schema="cases")
    for table in ("ticket_embedding", "ticket_duplicate"):
        enable_agency_rls("cases", table)


def downgrade() -> None:
    op.drop_table("ticket_duplicate", schema="cases")
    op.drop_table("ticket_embedding", schema="cases")
