"""Create the supply tables and access policies."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "supply_0002"
down_revision = "supply_0001"
branch_labels = None
depends_on = None


def _staff_and_system(table: str) -> None:
    # A ticket's requester does not get access to internal supplier threads.
    rule = "core_is_staff() OR (current_setting('app.role', true) = 'system' AND agency_id = core_current_agency())"
    op.execute(f"ALTER TABLE supply.{table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY service_access ON supply.{table} USING ({rule}) WITH CHECK ({rule})")


def upgrade() -> None:
    op.create_table(
        "supplier",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("region", sa.String(), nullable=False),
        sa.Column("portal_enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="supply",
    )
    op.create_table(
        "side_conversation",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("ticket_id", sa.String(), nullable=False),
        sa.Column("booking_ref", sa.String()),
        sa.Column("subject", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_by", postgresql.JSONB(), nullable=False),
        sa.Column("last_message_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="supply",
    )
    op.create_index(
        "ix_side_conversation_agency_id_created_at", "side_conversation", ["agency_id", "created_at"], schema="supply"
    )
    op.create_index("ix_side_conversation_ticket_id", "side_conversation", ["ticket_id"], schema="supply")
    _staff_and_system("side_conversation")
    op.create_table(
        "side_participant",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("side_conversation_id", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("ref", sa.String(), nullable=False),
        sa.Column("display_name", sa.String(), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("side_conversation_id", "kind", "ref"),
        schema="supply",
    )
    op.create_index(
        "ix_side_participant_agency_id_created_at", "side_participant", ["agency_id", "created_at"], schema="supply"
    )
    op.create_index(
        "ix_side_participant_side_conversation_id", "side_participant", ["side_conversation_id"], schema="supply"
    )
    _staff_and_system("side_participant")
    op.create_table(
        "side_message",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("side_conversation_id", sa.String(), nullable=False),
        sa.Column("author", postgresql.JSONB(), nullable=False),
        sa.Column("body", sa.String(), nullable=False),
        sa.Column("structured", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="supply",
    )
    op.create_index(
        "ix_side_message_agency_id_created_at", "side_message", ["agency_id", "created_at"], schema="supply"
    )
    op.create_index("ix_side_message_side_conversation_id", "side_message", ["side_conversation_id"], schema="supply")
    _staff_and_system("side_message")
    op.create_table(
        "waiver_request",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("side_conversation_id", sa.String(), nullable=False),
        sa.Column("booking_ref", sa.String(), nullable=False),
        sa.Column("supplier_id", sa.String(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema="supply",
    )
    op.create_index(
        "ix_waiver_request_agency_id_created_at", "waiver_request", ["agency_id", "created_at"], schema="supply"
    )
    op.create_index(
        "ix_waiver_request_side_conversation_id", "waiver_request", ["side_conversation_id"], schema="supply"
    )
    _staff_and_system("waiver_request")
    op.execute(
        "CREATE POLICY waiver_supplier ON supply.waiver_request FOR SELECT "
        "USING (supplier_id = core_current_supplier())"
    )

    # Resolve membership without a recursive RLS lookup on side_participant.
    op.execute("""
    CREATE FUNCTION supply.participates(thread_id text) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
      SELECT EXISTS (
        SELECT 1 FROM supply.side_participant p
        WHERE p.side_conversation_id = thread_id AND p.kind = 'supplier'
          AND p.ref = public.core_current_supplier()
      )
    $$
    """)
    op.execute("REVOKE ALL ON FUNCTION supply.participates(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION supply.participates(text) TO opsdesk_app")
    op.execute("CREATE POLICY supplier_thread ON supply.side_conversation FOR SELECT USING (supply.participates(id))")
    op.execute(
        "CREATE POLICY supplier_party ON supply.side_participant FOR SELECT "
        "USING (supply.participates(side_conversation_id))"
    )
    op.execute(
        "CREATE POLICY supplier_messages ON supply.side_message FOR SELECT "
        "USING (supply.participates(side_conversation_id))"
    )


def downgrade() -> None:
    op.drop_table("waiver_request", schema="supply")
    op.drop_table("side_message", schema="supply")
    op.drop_table("side_participant", schema="supply")
    op.drop_table("side_conversation", schema="supply")
    op.drop_table("supplier", schema="supply")
    op.execute("DROP FUNCTION supply.participates(text)")
