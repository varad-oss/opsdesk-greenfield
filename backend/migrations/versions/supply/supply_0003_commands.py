"""Bind supplier decisions to current membership and record tool retries."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "supply_0003"
down_revision = "supply_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER POLICY waiver_supplier ON supply.waiver_request USING "
        "(supplier_id = core_current_supplier() AND supply.participates(side_conversation_id))"
    )
    op.create_table(
        "command_receipt",
        sa.Column("command_key", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        schema="supply",
    )
    op.execute("ALTER TABLE supply.command_receipt ENABLE ROW LEVEL SECURITY")
    rule = "core_is_staff() OR (current_setting('app.role', true) = 'system' AND agency_id = core_current_agency())"
    op.execute(f"CREATE POLICY service_access ON supply.command_receipt USING ({rule}) WITH CHECK ({rule})")


def downgrade() -> None:
    op.drop_table("command_receipt", schema="supply")
    op.execute("ALTER POLICY waiver_supplier ON supply.waiver_request USING (supplier_id = core_current_supplier())")
