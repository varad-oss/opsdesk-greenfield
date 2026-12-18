"""Create the sla schema."""

from opsdesk.core.migrations import create_module_schema, drop_module_schema

revision = "sla_0001"
down_revision = None
branch_labels = ("sla",)
depends_on = ("platform_0001",)


def upgrade() -> None:
    create_module_schema("sla")


def downgrade() -> None:
    drop_module_schema("sla")
