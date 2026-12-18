"""Create the travel schema."""

from opsdesk.core.migrations import create_module_schema, drop_module_schema

revision = "travel_0001"
down_revision = None
branch_labels = ("travel",)
depends_on = ("platform_0001",)


def upgrade() -> None:
    create_module_schema("travel")


def downgrade() -> None:
    drop_module_schema("travel")
