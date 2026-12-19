"""Which agencies raised a ticket since a time, for jobs that visit every agency. It returns ids only."""

from alembic import op

revision = "cases_0006"
down_revision = "cases_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE FUNCTION cases.agencies_with_tickets_since(since timestamptz) RETURNS TABLE (agency_id text) "
        "LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$ "
        "SELECT DISTINCT t.agency_id FROM cases.ticket t WHERE t.created_at >= since ORDER BY 1 $$"
    )
    op.execute("REVOKE ALL ON FUNCTION cases.agencies_with_tickets_since(timestamptz) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION cases.agencies_with_tickets_since(timestamptz) TO opsdesk_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION cases.agencies_with_tickets_since(timestamptz)")
