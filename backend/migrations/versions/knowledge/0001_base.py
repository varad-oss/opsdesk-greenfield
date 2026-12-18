"""Create the knowledge schema."""

from opsdesk.core.migrations import create_module_schema, drop_module_schema

revision = "knowledge_0001"
down_revision = None
branch_labels = ("knowledge",)
depends_on = ("platform_0001",)


def upgrade() -> None:
    create_module_schema("knowledge")


def downgrade() -> None:
    drop_module_schema("knowledge")
