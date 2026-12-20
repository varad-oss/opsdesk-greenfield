"""What an agency thought of how its ticket was handled."""

import sqlalchemy as sa
from alembic import op

from opsdesk.core.migrations import enable_agency_rls

revision = "cases_0008"
down_revision = "cases_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ticket_rating",
        sa.Column("ticket_id", sa.String(), nullable=False),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("comment", sa.String(), nullable=True),
        sa.Column("rated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("ticket_id", name="pk_ticket_rating"),
        sa.ForeignKeyConstraint(
            ["ticket_id"], ["cases.ticket.id"], name="fk_ticket_rating_ticket_id", ondelete="CASCADE"
        ),
        schema="cases",
    )
    enable_agency_rls("cases", "ticket_rating")


def downgrade() -> None:
    op.drop_table("ticket_rating", schema="cases")
