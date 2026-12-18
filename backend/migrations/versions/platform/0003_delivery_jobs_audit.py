"""Delivery state of the outbox, jobs, idempotent answers, audit log and notifications."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from opsdesk.core.migrations import make_append_only

revision = "platform_0003"
down_revision = "platform_0002"
branch_labels = None
depends_on = None

S = "platform"


def _text(*names: str, nullable: bool = False) -> list[sa.Column[str]]:
    return [sa.Column(name, sa.String(), nullable=nullable) for name in names]


def _time(*names: str, nullable: bool = False) -> list[sa.Column[sa.DateTime]]:
    return [sa.Column(name, sa.DateTime(timezone=True), nullable=nullable) for name in names]


def upgrade() -> None:
    for column in (
        *_time("relayed_at", "failed_at", nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("handled_by", JSONB(), nullable=False, server_default="[]"),
        *_text("last_error", nullable=True),
    ):
        op.add_column("outbox_event", column, schema=S)
    op.drop_index("ix_outbox_event_undelivered", "outbox_event", schema=S)
    open_events = sa.text("delivered_at IS NULL AND failed_at IS NULL")
    op.create_index("ix_outbox_event_undelivered", "outbox_event", ["time"], schema=S, postgresql_where=open_events)
    op.create_index("ix_outbox_event_relayed_at", "outbox_event", ["relayed_at"], schema=S)

    op.create_table(
        "job",
        *_text("id", "kind", "state"),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        *_time("run_at", "created_at"),
        *_time("locked_until", "finished_at", nullable=True),
        *_text("idempotency_key", "last_error", nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_job"),
        sa.UniqueConstraint("kind", "idempotency_key", name="uq_job_kind_idempotency_key"),
        schema=S,
    )
    unfinished = sa.text("state IN ('queued', 'running')")
    op.create_index("ix_job_unfinished", "job", ["run_at"], schema=S, postgresql_where=unfinished)

    op.create_table(
        "idempotency_record",
        *_text("actor", "route", "key", "fingerprint", "token"),
        *_time("locked_until", "expires_at"),
        sa.Column("status", sa.Integer(), nullable=True),
        *_text("content_type", nullable=True),
        sa.Column("body", sa.LargeBinary(), nullable=True),
        sa.PrimaryKeyConstraint("actor", "route", "key", name="pk_idempotency_record"),
        schema=S,
    )
    op.create_index("ix_idempotency_record_expires_at", "idempotency_record", ["expires_at"], schema=S)

    op.create_table(
        "audit_event",
        *_text("id", "action", "entity_type", "entity_id", "data_hash"),
        *_text("agency_id", nullable=True),
        *_time("at"),
        sa.Column("actor", JSONB(), nullable=False),
        sa.Column("data", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_audit_event"),
        schema=S,
    )
    op.create_index("ix_audit_event_at_id", "audit_event", ["at", "id"], schema=S)
    op.create_index("ix_audit_event_entity", "audit_event", ["entity_type", "entity_id"], schema=S)
    op.create_index("ix_audit_event_agency_id_at", "audit_event", ["agency_id", "at"], schema=S)
    make_append_only(S, "audit_event")
    op.execute("ALTER TABLE platform.audit_event ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY audit_event_read ON platform.audit_event FOR SELECT USING (core_is_staff())")
    op.execute(
        "CREATE POLICY audit_event_add ON platform.audit_event FOR INSERT "
        "WITH CHECK (core_is_staff() OR agency_id IS NOT DISTINCT FROM core_current_agency())"
    )

    op.create_table(
        "notification",
        *_text("id", "user_id", "type", "title", "body"),
        *_text("link", nullable=True),
        sa.Column("data", JSONB(), nullable=False),
        *_time("created_at"),
        *_time("read_at", nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_notification"),
        schema=S,
    )
    op.create_index("ix_notification_user_id_created_at", "notification", ["user_id", "created_at"], schema=S)


def downgrade() -> None:
    for table in ("notification", "audit_event", "idempotency_record", "job"):
        op.drop_table(table, schema=S)
    op.drop_index("ix_outbox_event_relayed_at", "outbox_event", schema=S)
    op.drop_index("ix_outbox_event_undelivered", "outbox_event", schema=S)
    for column in ("relayed_at", "failed_at", "attempts", "next_attempt_at", "handled_by", "last_error"):
        op.drop_column("outbox_event", column, schema=S)
    op.create_index(
        "ix_outbox_event_undelivered",
        "outbox_event",
        ["time"],
        schema=S,
        postgresql_where=sa.text("delivered_at IS NULL"),
    )
