"""Allow the global detector to enumerate agencies and write staff-only disruption summaries."""

import sqlalchemy as sa
from alembic import op

revision = "travel_0004"
down_revision = "travel_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("disruption", sa.Column("active_key", sa.String(), nullable=True), schema="travel")
    op.create_unique_constraint("uq_disruption_active_key", "disruption", ["active_key"], schema="travel")
    worker = "current_setting('app.role',true)='system' AND public.core_current_agency() IS NULL"
    op.execute(f"CREATE POLICY disruption_worker ON travel.disruption USING ({worker}) WITH CHECK ({worker})")
    # Only agency IDs cross this boundary. All booking reads still use the agency's RLS scope.
    op.execute("""
        CREATE FUNCTION travel.booked_agencies() RETURNS TABLE (agency_id text)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
            SELECT DISTINCT b.agency_id FROM travel.booking b
            WHERE current_setting('app.role',true)='system' AND public.core_current_agency() IS NULL
              AND b.status='confirmed' ORDER BY 1
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION travel.booked_agencies() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION travel.booked_agencies() TO opsdesk_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION travel.booked_agencies()")
    op.execute("DROP POLICY disruption_worker ON travel.disruption")
    op.drop_constraint("uq_disruption_active_key", "disruption", schema="travel", type_="unique")
    op.drop_column("disruption", "active_key", schema="travel")
