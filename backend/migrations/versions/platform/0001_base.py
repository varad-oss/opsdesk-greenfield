"""Extensions, default privileges, row-level security helpers and the platform schema."""

from alembic import op

from opsdesk.core.migrations import create_module_schema, drop_module_schema

revision = "platform_0001"
down_revision = None
branch_labels = ("platform",)
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE opsdesk_owner GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO opsdesk_app"
    )
    op.execute("ALTER DEFAULT PRIVILEGES FOR ROLE opsdesk_owner GRANT USAGE, SELECT ON SEQUENCES TO opsdesk_app")
    # Unset values give NULL, so a connection with no tenant context matches no agency rows.
    op.execute(
        "CREATE FUNCTION core_current_agency() RETURNS text LANGUAGE sql STABLE "
        "AS $$ SELECT nullif(current_setting('app.agency_id', true), '') $$"
    )
    op.execute(
        "CREATE FUNCTION core_current_supplier() RETURNS text LANGUAGE sql STABLE "
        "AS $$ SELECT nullif(current_setting('app.supplier_id', true), '') $$"
    )
    op.execute(
        "CREATE FUNCTION core_is_staff() RETURNS boolean LANGUAGE sql STABLE "
        "AS $$ SELECT coalesce(current_setting('app.role', true), '') "
        "IN ('ops_agent', 'escalation_manager', 'ops_lead', 'admin') $$"
    )
    create_module_schema("platform")


def downgrade() -> None:
    drop_module_schema("platform")
    op.execute("DROP FUNCTION core_is_staff()")
    op.execute("DROP FUNCTION core_current_supplier()")
    op.execute("DROP FUNCTION core_current_agency()")
    op.execute("ALTER DEFAULT PRIVILEGES FOR ROLE opsdesk_owner REVOKE USAGE, SELECT ON SEQUENCES FROM opsdesk_app")
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE opsdesk_owner "
        "REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM opsdesk_app"
    )
    op.execute("DROP EXTENSION IF EXISTS pgcrypto")
    op.execute("DROP EXTENSION IF EXISTS vector")
