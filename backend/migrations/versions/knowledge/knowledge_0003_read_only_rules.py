"""Only the owner seed may publish global policy rules."""

from alembic import op

revision = "knowledge_0003"
down_revision = "knowledge_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("REVOKE INSERT, UPDATE, DELETE ON knowledge.policy_rule FROM opsdesk_app")


def downgrade() -> None:
    op.execute("GRANT INSERT, UPDATE, DELETE ON knowledge.policy_rule TO opsdesk_app")
