"""Routing decisions. The rules themselves live in code (opsdesk/routing/rules.py)."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from opsdesk.core.migrations import enable_agency_rls

revision = "routing_0002"
down_revision = "routing_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "routing_decision",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("ticket_id", sa.String(), nullable=False),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("assignee_id", sa.String(), nullable=True),
        sa.Column("queue", sa.String(), nullable=False),
        sa.Column("factors", JSONB(), nullable=False),
        sa.Column("reason_text", sa.String(), nullable=False),
        sa.Column("decided_by", JSONB(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_routing_decision"),
        schema="routing",
    )
    columns = ["ticket_id", "seq"]
    op.create_index("ix_routing_decision_ticket_id_seq", "routing_decision", columns, schema="routing")
    enable_agency_rls("routing", "routing_decision")


def downgrade() -> None:
    op.drop_table("routing_decision", schema="routing")
