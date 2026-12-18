"""Agencies, users and presence."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "iam_0002"
down_revision = "iam_0001"
branch_labels = None
depends_on = None

READABLE = "id, email, display_name, role, agency_id, supplier_id, region, skills, is_active, created_at, updated_at"


def _timestamps() -> list[sa.Column[sa.DateTime]]:
    return [
        sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
        for name in ("created_at", "updated_at")
    ]


def upgrade() -> None:
    op.create_table(
        "agency",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("city", sa.String(), nullable=False),
        sa.Column("country", sa.String(), nullable=False),
        sa.Column("home_region", sa.String(), nullable=False),
        sa.Column("timezone", sa.String(), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_agency"),
        sa.UniqueConstraint("code", name="uq_agency_code"),
        schema="iam",
    )
    op.create_table(
        "app_user",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("display_name", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("agency_id", sa.String(), nullable=True),
        sa.Column("supplier_id", sa.String(), nullable=True),
        sa.Column("region", sa.String(), nullable=True),
        sa.Column("skills", JSONB(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("password_hash", sa.String(), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_app_user"),
        sa.UniqueConstraint("email", name="uq_app_user_email"),
        sa.ForeignKeyConstraint(["agency_id"], ["iam.agency.id"], name="fk_app_user_agency_id"),
        sa.CheckConstraint("email = lower(email)", name="ck_app_user_email_lowercase"),
        sa.CheckConstraint("(role = 'agency_user') = (agency_id IS NOT NULL)", name="ck_app_user_agency_matches_role"),
        sa.CheckConstraint("(role = 'supplier') = (supplier_id IS NOT NULL)", name="ck_app_user_supplier_matches_role"),
        schema="iam",
    )
    op.create_index("ix_app_user_agency_id_created_at", "app_user", ["agency_id", "created_at"], schema="iam")
    op.create_table(
        "presence",
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("user_id", name="pk_presence"),
        sa.ForeignKeyConstraint(["user_id"], ["iam.app_user.id"], name="fk_presence_user_id", ondelete="CASCADE"),
        schema="iam",
    )

    for table, rule in (
        ("agency", "core_is_staff() OR id = core_current_agency()"),
        ("app_user", "core_is_staff() OR agency_id = core_current_agency()"),
        ("presence", "core_is_staff()"),
    ):
        op.execute(f"ALTER TABLE iam.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_scope ON iam.{table} USING ({rule}) WITH CHECK ({rule})")

    # Accounts are written by the seed (owner role). The app reads them, without the password hash.
    op.execute("REVOKE ALL ON iam.agency, iam.app_user FROM opsdesk_app")
    op.execute("GRANT SELECT ON iam.agency TO opsdesk_app")
    op.execute(f"GRANT SELECT ({READABLE}) ON iam.app_user TO opsdesk_app")

    # Sign-in happens before there is a tenant, so it needs one narrow way past row-level security.
    op.execute(
        "CREATE FUNCTION iam.login_lookup(p_email text) RETURNS TABLE (id text, display_name text, role text, "
        "agency_id text, supplier_id text, region text, password_hash text) "
        "LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$ "
        "SELECT u.id, u.display_name, u.role, u.agency_id, u.supplier_id, u.region, u.password_hash "
        "FROM iam.app_user u WHERE u.email = lower(p_email) AND u.is_active $$"
    )
    op.execute("REVOKE ALL ON FUNCTION iam.login_lookup(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION iam.login_lookup(text) TO opsdesk_app")


def downgrade() -> None:
    op.execute("DROP FUNCTION iam.login_lookup(text)")
    op.drop_table("presence", schema="iam")
    op.drop_table("app_user", schema="iam")
    op.drop_table("agency", schema="iam")
