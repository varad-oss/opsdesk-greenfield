"""Create the agent schema."""

from opsdesk.core.migrations import create_module_schema, drop_module_schema

revision = "agent_0001"
down_revision = None
branch_labels = ("agent",)
depends_on = ("platform_0001",)


def upgrade() -> None:
    create_module_schema("agent")


def downgrade() -> None:
    drop_module_schema("agent")
