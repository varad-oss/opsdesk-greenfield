"""Which agencies have unfinished tickets, for jobs that visit every agency. It returns ids only, never a ticket."""

from alembic import op

revision = "cases_0005"
down_revision = "cases_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE FUNCTION cases.agencies_with_open_tickets() RETURNS TABLE (agency_id text) "
        "LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$ "
        "SELECT DISTINCT t.agency_id FROM cases.ticket t WHERE t.resolved_at IS NULL ORDER BY 1 $$"
    )
    op.execute("REVOKE ALL ON FUNCTION cases.agencies_with_open_tickets() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION cases.agencies_with_open_tickets() TO opsdesk_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION cases.agencies_with_open_tickets()")
