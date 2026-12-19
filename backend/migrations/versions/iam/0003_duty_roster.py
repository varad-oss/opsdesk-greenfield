"""The duty roster for routing.

Routing runs for jobs and for an agency's assistant, who may not read staff accounts or presence. This is one narrow
way past row-level security, like iam.login_lookup: ops agents only, without email addresses.
"""

from alembic import op

revision = "iam_0003"
down_revision = "iam_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE FUNCTION iam.duty_roster() RETURNS TABLE (id text, display_name text, region text, skills jsonb, "
        "status text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$ "
        "SELECT u.id, u.display_name, u.region, u.skills, coalesce(p.status, 'offline') "
        "FROM iam.app_user u LEFT JOIN iam.presence p ON p.user_id = u.id "
        "WHERE u.role = 'ops_agent' AND u.is_active ORDER BY u.id $$"
    )
    op.execute("REVOKE ALL ON FUNCTION iam.duty_roster() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION iam.duty_roster() TO opsdesk_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION iam.duty_roster()")
