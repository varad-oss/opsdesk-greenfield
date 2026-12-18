"""Create the cases schema."""

from opsdesk.core.migrations import create_module_schema, drop_module_schema

revision = "cases_0001"
down_revision = None
branch_labels = ("cases",)
depends_on = ("platform_0001",)


def upgrade() -> None:
    create_module_schema("cases")


def downgrade() -> None:
    drop_module_schema("cases")
