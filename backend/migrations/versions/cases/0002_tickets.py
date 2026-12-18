"""Tickets, messages, timeline, escalations and idempotent answers.

Ticket numbers come from a sequence rather than a counter table: creating tickets then never waits on a lock.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from opsdesk.core.migrations import enable_agency_rls

revision = "cases_0002"
down_revision = "cases_0001"
branch_labels = None
depends_on = None


def _text(*names: str, nullable: bool = False) -> list[sa.Column[str]]:
    return [sa.Column(name, sa.String(), nullable=nullable) for name in names]


def _time(*names: str, nullable: bool = False) -> list[sa.Column[sa.DateTime]]:
    return [sa.Column(name, sa.DateTime(timezone=True), nullable=nullable) for name in names]


def _json(*names: str, nullable: bool = False) -> list[sa.Column[JSONB]]:
    return [sa.Column(name, JSONB(), nullable=nullable) for name in names]


def _child(table: str, *columns: sa.Column[object]) -> None:
    op.create_table(
        table,
        *_text("id", "ticket_id", "agency_id"),
        *columns,
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
        sa.ForeignKeyConstraint(["ticket_id"], ["cases.ticket.id"], name=f"fk_{table}_ticket_id", ondelete="CASCADE"),
        schema="cases",
    )


def upgrade() -> None:
    op.execute("CREATE SEQUENCE cases.ticket_number_seq START 10001")
    op.create_table(
        "ticket",
        *_text("id", "ticket_number", "agency_id", "requester_id", "title", "description", "priority", "status"),
        *_text("queue", "created_via"),
        *_text("intent_code", "intent_source", "booking_ref", "booking_item_id", "lcd_local", nullable=True),
        *_text("hotel_timezone", "region", "assignee_id", "case_group_id", "escalation_id", nullable=True),
        sa.Column("intent_confidence", sa.Float(), nullable=True),
        *_json("created_by", "theme_ids", "tags"),
        *_time("due_at", "created_at", "updated_at"),
        *_time("check_in_at", "lcd_at", "resolved_at", nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_ticket"),
        sa.UniqueConstraint("ticket_number", name="uq_ticket_ticket_number"),
        schema="cases",
    )
    for name, columns in (
        ("agency_id_created_at", ["agency_id", "created_at"]),
        ("created_at_id", ["created_at", "id"]),
        ("updated_at_id", ["updated_at", "id"]),
        ("booking_ref", ["booking_ref"]),
        ("assignee_id", ["assignee_id"]),
    ):
        op.create_index(f"ix_ticket_{name}", "ticket", columns, schema="cases")
    op.create_index(
        "ix_ticket_unfinished_due_at",
        "ticket",
        ["due_at"],
        schema="cases",
        postgresql_where=sa.text("resolved_at IS NULL"),
    )

    seq = sa.Identity(always=True)
    _child(
        "ticket_message",
        sa.Column("seq", sa.BigInteger(), seq, nullable=False),
        *_text("kind", "body"),
        *_json("author", "attachment_document_ids"),
        *_time("created_at"),
    )
    _child(
        "timeline_event",
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        *_text("type", "summary"),
        *_json("actor", "data"),
        *_time("at"),
    )
    _child(
        "escalation",
        *_text("from_user_id", "reason", "state"),
        *_text("to_user_id", "brief_id", nullable=True),
        *_time("created_at"),
    )
    for table, column in (("ticket_message", "created_at"), ("timeline_event", "at"), ("escalation", "created_at")):
        op.create_index(f"ix_{table}_agency_id_{column}", table, ["agency_id", column], schema="cases")
    for table in ("ticket_message", "timeline_event"):
        op.create_index(f"ix_{table}_ticket_id_seq", table, ["ticket_id", "seq"], schema="cases")
    op.create_index("ix_escalation_ticket_id", "escalation", ["ticket_id"], schema="cases")

    op.create_table(
        "done_once",
        *_text("actor", "action", "key"),
        *_text("agency_id", nullable=True),
        *_json("answer", nullable=True),
        *_time("created_at"),
        sa.PrimaryKeyConstraint("actor", "action", "key", name="pk_done_once"),
        schema="cases",
    )

    for table in ("ticket", "timeline_event", "escalation", "done_once"):
        enable_agency_rls("cases", table)
    # An agency may never read an internal note, even through a query that forgets to say so. Its assistant may
    # write one. Nobody edits or deletes messages.
    own = "agency_id = core_current_agency()"
    op.execute("ALTER TABLE cases.ticket_message ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY ticket_message_read ON cases.ticket_message FOR SELECT "
        f"USING (core_is_staff() OR ({own} AND kind = 'public'))"
    )
    op.execute(
        f"CREATE POLICY ticket_message_add ON cases.ticket_message FOR INSERT WITH CHECK (core_is_staff() OR {own})"
    )


def downgrade() -> None:
    for table in ("done_once", "escalation", "timeline_event", "ticket_message", "ticket"):
        op.drop_table(table, schema="cases")
    op.execute("DROP SEQUENCE cases.ticket_number_seq")
