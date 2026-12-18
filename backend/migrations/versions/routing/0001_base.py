"""Create the routing schema."""

from opsdesk.core.migrations import create_module_schema, drop_module_schema

revision = "routing_0001"
down_revision = None
branch_labels = ("routing",)
depends_on = ("platform_0001",)


def upgrade() -> None:
    create_module_schema("routing")


def downgrade() -> None:
    drop_module_schema("routing")
