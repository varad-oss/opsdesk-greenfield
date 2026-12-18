"""Create the insights schema."""

from opsdesk.core.migrations import create_module_schema, drop_module_schema

revision = "insights_0001"
down_revision = None
branch_labels = ("insights",)
depends_on = ("platform_0001",)


def upgrade() -> None:
    create_module_schema("insights")


def downgrade() -> None:
    drop_module_schema("insights")
