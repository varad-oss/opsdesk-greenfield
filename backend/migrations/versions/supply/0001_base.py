"""Create the supply schema."""

from opsdesk.core.migrations import create_module_schema, drop_module_schema

revision = "supply_0001"
down_revision = None
branch_labels = ("supply",)
depends_on = ("platform_0001",)


def upgrade() -> None:
    create_module_schema("supply")


def downgrade() -> None:
    drop_module_schema("supply")
