"""Create the documents schema."""

from opsdesk.core.migrations import create_module_schema, drop_module_schema

revision = "documents_0001"
down_revision = None
branch_labels = ("documents",)
depends_on = ("platform_0001",)


def upgrade() -> None:
    create_module_schema("documents")


def downgrade() -> None:
    drop_module_schema("documents")
