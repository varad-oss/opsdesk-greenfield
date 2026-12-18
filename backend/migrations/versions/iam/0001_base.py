"""Create the iam schema."""

from opsdesk.core.migrations import create_module_schema, drop_module_schema

revision = "iam_0001"
down_revision = None
branch_labels = ("iam",)
depends_on = ("platform_0001",)


def upgrade() -> None:
    create_module_schema("iam")


def downgrade() -> None:
    drop_module_schema("iam")
