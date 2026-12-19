"""Themes, what the job assigned, and links to product work. The four themes contract §16.3 names come with it."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from opsdesk.core.migrations import enable_agency_rls

revision = "insights_0002"
down_revision = "insights_0001"
branch_labels = None
depends_on = None

THEMES = (
    ("thm_refund_delay", "refund delay", "Refunds that take longer than promised."),
    ("thm_airspace_disruption", "airspace disruption", "Trips affected by an airspace closure."),
    ("thm_name_correction", "name correction", "Traveller names that need correcting."),
    ("thm_overbooking", "overbooking", "Hotels that cannot honour a booking."),
)


def upgrade() -> None:
    # No agency_id: a theme is a name shared by every agency. Only TBO managers read them (insights/api.py).
    theme = op.create_table(
        "theme",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=False),
        sa.Column("created_by", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id", name="pk_theme"),
        schema="insights",
    )
    op.bulk_insert(theme, [{"id": i, "label": n, "description": d, "created_by": "human"} for i, n, d in THEMES])
    op.create_table(
        "ticket_theme",
        sa.Column("ticket_id", sa.String(), nullable=False),
        sa.Column("theme_id", sa.String(), nullable=False),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("ticket_id", "theme_id", name="pk_ticket_theme"),
        sa.ForeignKeyConstraint(["theme_id"], ["insights.theme.id"], name="fk_ticket_theme_theme_id"),
        schema="insights",
    )
    enable_agency_rls("insights", "ticket_theme")
    op.create_table(
        "product_link",
        sa.Column("theme_id", sa.String(), nullable=False),
        sa.Column("system", sa.String(), nullable=False),
        sa.Column("key_or_url", sa.String(), nullable=False),
        sa.Column("created_by", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("theme_id", name="pk_product_link"),
        sa.ForeignKeyConstraint(["theme_id"], ["insights.theme.id"], name="fk_product_link_theme_id"),
        schema="insights",
    )
    op.execute("ALTER TABLE insights.product_link ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY product_link_staff ON insights.product_link USING (core_is_staff()) WITH CHECK (core_is_staff())"
    )


def downgrade() -> None:
    for table in ("product_link", "ticket_theme", "theme"):
        op.drop_table(table, schema="insights")
