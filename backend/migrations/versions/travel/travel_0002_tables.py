"""Create the travel tables and access policies."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from opsdesk.core.migrations import enable_agency_rls

revision = "travel_0002"
down_revision = "travel_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "booking",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("booking_ref", sa.String(), unique=True, nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("lead_traveller", sa.String(), nullable=False),
        sa.Column("total", sa.BigInteger(), nullable=False),
        sa.Column("paid", sa.BigInteger(), nullable=False),
        sa.Column("agency_notes", sa.String()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="travel",
    )
    op.create_index("ix_booking_agency_id_created_at", "booking", ["agency_id", "created_at"], schema="travel")
    enable_agency_rls("travel", "booking")
    op.create_table(
        "booking_item",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("booking_ref", sa.String(), nullable=False),
        sa.Column("supplier_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("check_in_at", sa.DateTime(timezone=True)),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="travel",
    )
    op.create_index(
        "ix_booking_item_agency_id_created_at", "booking_item", ["agency_id", "created_at"], schema="travel"
    )
    op.create_index("ix_booking_item_booking_ref", "booking_item", ["booking_ref"], schema="travel")
    enable_agency_rls("travel", "booking_item")
    op.create_table(
        "traveller",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("booking_ref", sa.String(), nullable=False),
        sa.Column("full_name", sa.String(), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="travel",
    )
    op.create_index("ix_traveller_agency_id_created_at", "traveller", ["agency_id", "created_at"], schema="travel")
    op.create_index("ix_traveller_booking_ref", "traveller", ["booking_ref"], schema="travel")
    enable_agency_rls("travel", "traveller")
    op.create_table(
        "cancellation_policy",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("booking_item_id", sa.String(), unique=True, nullable=False),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("timezone", sa.String(), nullable=False),
        sa.Column("tiers", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="travel",
    )
    op.create_index(
        "ix_cancellation_policy_agency_id_created_at",
        "cancellation_policy",
        ["agency_id", "created_at"],
        schema="travel",
    )
    enable_agency_rls("travel", "cancellation_policy")
    op.create_table(
        "payment",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("booking_ref", sa.String(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("method", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="travel",
    )
    op.create_index("ix_payment_agency_id_created_at", "payment", ["agency_id", "created_at"], schema="travel")
    op.create_index("ix_payment_booking_ref", "payment", ["booking_ref"], schema="travel")
    enable_agency_rls("travel", "payment")
    op.create_table(
        "refund",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("booking_ref", sa.String(), nullable=False),
        sa.Column("refund_ref", sa.String(), unique=True, nullable=False),
        sa.Column("operation_id", sa.String()),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("destination", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("expected_by", sa.DateTime(timezone=True)),
        sa.Column("history", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="travel",
    )
    op.create_index("ix_refund_agency_id_created_at", "refund", ["agency_id", "created_at"], schema="travel")
    op.create_index("ix_refund_booking_ref", "refund", ["booking_ref"], schema="travel")
    enable_agency_rls("travel", "refund")
    op.create_table(
        "flight_status",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("carrier", sa.String(), nullable=False),
        sa.Column("number", sa.String(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("carrier", "number", "date"),
        schema="travel",
    )
    op.create_table(
        "advisory",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("region", sa.String(), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="travel",
    )
    op.create_table(
        "disruption",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("window_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_to", sa.DateTime(timezone=True), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="travel",
    )
    op.execute("ALTER TABLE travel.disruption ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY disruption_read ON travel.disruption FOR SELECT USING (core_is_staff())")


def downgrade() -> None:
    op.drop_table("disruption", schema="travel")
    op.drop_table("advisory", schema="travel")
    op.drop_table("flight_status", schema="travel")
    op.drop_table("refund", schema="travel")
    op.drop_table("payment", schema="travel")
    op.drop_table("cancellation_policy", schema="travel")
    op.drop_table("traveller", schema="travel")
    op.drop_table("booking_item", schema="travel")
    op.drop_table("booking", schema="travel")
