"""What was last announced about a ticket's due time. The policies themselves live in code (opsdesk/sla/public.py)."""

import sqlalchemy as sa
from alembic import op

from opsdesk.core.migrations import enable_agency_rls

revision = "sla_0002"
down_revision = "sla_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sla_clock",
        sa.Column("ticket_id", sa.String(), nullable=False),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("announced_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("ticket_id", name="pk_sla_clock"),
        schema="sla",
    )
    enable_agency_rls("sla", "sla_clock")


def downgrade() -> None:
    op.drop_table("sla_clock", schema="sla")
