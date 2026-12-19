"""How many unfinished tickets each person has, for routing.

Counted over every agency, also when routing runs for one of them. It returns numbers only, never a ticket.
"""

from alembic import op

revision = "cases_0004"
down_revision = "cases_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE FUNCTION cases.open_load() RETURNS TABLE (user_id text, tickets bigint) "
        "LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$ "
        "SELECT t.assignee_id, count(*) FROM cases.ticket t "
        "WHERE t.assignee_id IS NOT NULL AND t.resolved_at IS NULL GROUP BY t.assignee_id $$"
    )
    op.execute("REVOKE ALL ON FUNCTION cases.open_load() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION cases.open_load() TO opsdesk_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION cases.open_load()")
