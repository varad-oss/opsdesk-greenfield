"""Create the transactions schema."""

from opsdesk.core.migrations import create_module_schema, drop_module_schema

revision = "transactions_0001"
down_revision = None
branch_labels = ("transactions",)
depends_on = ("platform_0001",)


def upgrade() -> None:
    create_module_schema("transactions")


def downgrade() -> None:
    drop_module_schema("transactions")
