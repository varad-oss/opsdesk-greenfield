"""One outstanding change per hotel booking and a provider receipt for independent verification."""

import sqlalchemy as sa
from alembic import op

revision = "travel_0003"
down_revision = "travel_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("pending_operation_id", "last_operation_id", "external_ref"):
        op.add_column("booking", sa.Column(name, sa.String(), nullable=True), schema="travel")


def downgrade() -> None:
    for name in ("external_ref", "last_operation_id", "pending_operation_id"):
        op.drop_column("booking", name, schema="travel")
