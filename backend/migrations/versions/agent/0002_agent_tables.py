"""Agent tables with row-level security, and the LangGraph checkpointer schema (contract §7)."""

import sqlalchemy as sa
from alembic import op
from langgraph.checkpoint.postgres.base import BasePostgresSaver
from sqlalchemy.dialects import postgresql

from opsdesk.core.migrations import create_module_schema, drop_module_schema, enable_agency_rls

revision = "agent_0002"
down_revision = "agent_0001"
branch_labels = None
depends_on = None

AGENCY_TABLES = (
    "session",
    "message",
    "run",
    "step",
    "case_issue",
    "finding",
    "resolution_option",
    "consent_request",
    "handoff_brief",
    "follow_up",
    "wait",
)


def _create_checkpointer() -> None:
    """The library's own setup() statements, inside this transaction.

    CONCURRENTLY is dropped because it cannot run in a transaction; the tables are empty here. Recording each
    version in checkpoint_migrations makes a later AsyncPostgresSaver.setup() a no-op.
    """
    create_module_schema("agent_ckpt")
    op.execute("SET LOCAL search_path TO agent_ckpt")
    for version, statement in enumerate(BasePostgresSaver.MIGRATIONS):
        op.execute(statement.replace("CONCURRENTLY ", ""))
        op.execute(sa.text("INSERT INTO checkpoint_migrations (v) VALUES (:v)").bindparams(v=version))
    op.execute("SET LOCAL search_path TO DEFAULT")


def upgrade() -> None:
    op.create_table(
        "bulk_plan",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("disruption_id", sa.String(), nullable=False),
        sa.Column("items", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bulk_plan")),
        schema="agent",
    )
    op.create_index(op.f("ix_bulk_plan_disruption_id"), "bulk_plan", ["disruption_id"], unique=False, schema="agent")
    op.create_table(
        "case_issue",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("session_id", sa.String(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("summary", sa.String(), nullable=False),
        sa.Column("intent_code", sa.String(), nullable=False),
        sa.Column("explicit_request", sa.String(), nullable=True),
        sa.Column("entities", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("missing", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("ambiguities", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("ticket_id", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_case_issue")),
        schema="agent",
    )
    op.create_index(
        "ix_case_issue_agency_id_created_at", "case_issue", ["agency_id", "created_at"], unique=False, schema="agent"
    )
    op.create_index(op.f("ix_case_issue_session_id"), "case_issue", ["session_id"], unique=False, schema="agent")
    op.create_index(op.f("ix_case_issue_ticket_id"), "case_issue", ["ticket_id"], unique=False, schema="agent")
    op.create_table(
        "consent_request",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("session_id", sa.String(), nullable=False),
        sa.Column("issue_id", sa.String(), nullable=False),
        sa.Column("operation_id", sa.String(), nullable=False),
        sa.Column("quote_hash", sa.String(), nullable=False),
        sa.Column("summary_text", sa.String(), nullable=False),
        sa.Column("charge_minor", sa.BigInteger(), nullable=False),
        sa.Column("conditions_offered", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consent_request")),
        schema="agent",
    )
    op.create_index(
        "ix_consent_request_agency_id_created_at",
        "consent_request",
        ["agency_id", "created_at"],
        unique=False,
        schema="agent",
    )
    op.create_index(
        op.f("ix_consent_request_operation_id"), "consent_request", ["operation_id"], unique=False, schema="agent"
    )
    op.create_index(
        op.f("ix_consent_request_session_id"), "consent_request", ["session_id"], unique=False, schema="agent"
    )
    op.create_table(
        "finding",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("issue_id", sa.String(), nullable=False),
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("claim", sa.String(), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("source", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("authority_rank", sa.Integer(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("conflicts_with", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_finding")),
        schema="agent",
    )
    op.create_index(
        "ix_finding_agency_id_created_at", "finding", ["agency_id", "created_at"], unique=False, schema="agent"
    )
    op.create_index(op.f("ix_finding_issue_id"), "finding", ["issue_id"], unique=False, schema="agent")
    op.create_index(op.f("ix_finding_run_id"), "finding", ["run_id"], unique=False, schema="agent")
    op.create_table(
        "follow_up",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("ticket_id", sa.String(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("check", sa.String(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("created_by", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_follow_up")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_follow_up_idempotency_key")),
        schema="agent",
    )
    op.create_index(
        "ix_follow_up_agency_id_created_at", "follow_up", ["agency_id", "created_at"], unique=False, schema="agent"
    )
    op.create_index("ix_follow_up_state_due_at", "follow_up", ["state", "due_at"], unique=False, schema="agent")
    op.create_index(op.f("ix_follow_up_ticket_id"), "follow_up", ["ticket_id"], unique=False, schema="agent")
    op.create_table(
        "handoff_brief",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("ticket_id", sa.String(), nullable=False),
        sa.Column("session_id", sa.String(), nullable=True),
        sa.Column("brief", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_handoff_brief")),
        schema="agent",
    )
    op.create_index(
        "ix_handoff_brief_agency_id_created_at",
        "handoff_brief",
        ["agency_id", "created_at"],
        unique=False,
        schema="agent",
    )
    op.create_index(op.f("ix_handoff_brief_ticket_id"), "handoff_brief", ["ticket_id"], unique=False, schema="agent")
    op.create_table(
        "message",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("session_id", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("content", sa.String(), nullable=False),
        sa.Column("attachment_document_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("run_id", sa.String(), nullable=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_message")),
        schema="agent",
    )
    op.create_index(
        "ix_message_agency_id_created_at", "message", ["agency_id", "created_at"], unique=False, schema="agent"
    )
    op.create_index(op.f("ix_message_session_id"), "message", ["session_id"], unique=False, schema="agent")
    op.create_table(
        "resolution_option",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("issue_id", sa.String(), nullable=False),
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("explanation", sa.String(), nullable=False),
        sa.Column("quote_id", sa.String(), nullable=True),
        sa.Column("charge_minor", sa.BigInteger(), nullable=True),
        sa.Column("is_requested_action", sa.Boolean(), nullable=False),
        sa.Column("is_retention_offer", sa.Boolean(), nullable=False),
        sa.Column("recommended", sa.Boolean(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("constraints", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resolution_option")),
        schema="agent",
    )
    op.create_index(
        "ix_resolution_option_agency_id_created_at",
        "resolution_option",
        ["agency_id", "created_at"],
        unique=False,
        schema="agent",
    )
    op.create_index(
        op.f("ix_resolution_option_issue_id"), "resolution_option", ["issue_id"], unique=False, schema="agent"
    )
    op.create_index(op.f("ix_resolution_option_run_id"), "resolution_option", ["run_id"], unique=False, schema="agent")
    op.create_table(
        "run",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("session_id", sa.String(), nullable=True),
        sa.Column("ticket_id", sa.String(), nullable=True),
        sa.Column("trigger", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("stage", sa.String(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cost_minor", sa.BigInteger(), nullable=False),
        sa.Column("tokens_in", sa.Integer(), nullable=False),
        sa.Column("tokens_out", sa.Integer(), nullable=False),
        sa.Column("model_calls", sa.Integer(), nullable=False),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_run")),
        schema="agent",
    )
    op.create_index("ix_run_agency_id_created_at", "run", ["agency_id", "created_at"], unique=False, schema="agent")
    op.create_index(op.f("ix_run_session_id"), "run", ["session_id"], unique=False, schema="agent")
    op.create_index(op.f("ix_run_ticket_id"), "run", ["ticket_id"], unique=False, schema="agent")
    op.create_table(
        "session",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("ticket_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_session")),
        schema="agent",
    )
    op.create_index(
        "ix_session_agency_id_created_at", "session", ["agency_id", "created_at"], unique=False, schema="agent"
    )
    op.create_index(op.f("ix_session_user_id"), "session", ["user_id"], unique=False, schema="agent")
    op.create_table(
        "step",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("stage", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("summary", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("cost_minor", sa.BigInteger(), nullable=True),
        sa.Column("sources", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_step")),
        schema="agent",
    )
    op.create_index("ix_step_agency_id_created_at", "step", ["agency_id", "created_at"], unique=False, schema="agent")
    op.create_index(op.f("ix_step_run_id"), "step", ["run_id"], unique=False, schema="agent")
    op.create_table(
        "wait",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("run_id", sa.String(), nullable=False),
        sa.Column("waiting_for", sa.String(), nullable=False),
        sa.Column("correlation_key", sa.String(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("agency_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wait")),
        schema="agent",
    )
    op.create_index("ix_wait_agency_id_created_at", "wait", ["agency_id", "created_at"], unique=False, schema="agent")
    op.create_index(
        "ix_wait_correlation_key_open", "wait", ["correlation_key", "resolved_at"], unique=False, schema="agent"
    )
    op.create_index(op.f("ix_wait_run_id"), "wait", ["run_id"], unique=False, schema="agent")

    for table in AGENCY_TABLES:
        enable_agency_rls("agent", table)
    op.execute("ALTER TABLE agent.bulk_plan ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY bulk_plan_staff ON agent.bulk_plan USING (core_is_staff()) WITH CHECK (core_is_staff())")
    _create_checkpointer()


def downgrade() -> None:
    drop_module_schema("agent_ckpt")
    op.drop_index(op.f("ix_wait_run_id"), table_name="wait", schema="agent")
    op.drop_index("ix_wait_correlation_key_open", table_name="wait", schema="agent")
    op.drop_index("ix_wait_agency_id_created_at", table_name="wait", schema="agent")
    op.drop_table("wait", schema="agent")
    op.drop_index(op.f("ix_step_run_id"), table_name="step", schema="agent")
    op.drop_index("ix_step_agency_id_created_at", table_name="step", schema="agent")
    op.drop_table("step", schema="agent")
    op.drop_index(op.f("ix_session_user_id"), table_name="session", schema="agent")
    op.drop_index("ix_session_agency_id_created_at", table_name="session", schema="agent")
    op.drop_table("session", schema="agent")
    op.drop_index(op.f("ix_run_ticket_id"), table_name="run", schema="agent")
    op.drop_index(op.f("ix_run_session_id"), table_name="run", schema="agent")
    op.drop_index("ix_run_agency_id_created_at", table_name="run", schema="agent")
    op.drop_table("run", schema="agent")
    op.drop_index(op.f("ix_resolution_option_run_id"), table_name="resolution_option", schema="agent")
    op.drop_index(op.f("ix_resolution_option_issue_id"), table_name="resolution_option", schema="agent")
    op.drop_index("ix_resolution_option_agency_id_created_at", table_name="resolution_option", schema="agent")
    op.drop_table("resolution_option", schema="agent")
    op.drop_index(op.f("ix_message_session_id"), table_name="message", schema="agent")
    op.drop_index("ix_message_agency_id_created_at", table_name="message", schema="agent")
    op.drop_table("message", schema="agent")
    op.drop_index(op.f("ix_handoff_brief_ticket_id"), table_name="handoff_brief", schema="agent")
    op.drop_index("ix_handoff_brief_agency_id_created_at", table_name="handoff_brief", schema="agent")
    op.drop_table("handoff_brief", schema="agent")
    op.drop_index(op.f("ix_follow_up_ticket_id"), table_name="follow_up", schema="agent")
    op.drop_index("ix_follow_up_state_due_at", table_name="follow_up", schema="agent")
    op.drop_index("ix_follow_up_agency_id_created_at", table_name="follow_up", schema="agent")
    op.drop_table("follow_up", schema="agent")
    op.drop_index(op.f("ix_finding_run_id"), table_name="finding", schema="agent")
    op.drop_index(op.f("ix_finding_issue_id"), table_name="finding", schema="agent")
    op.drop_index("ix_finding_agency_id_created_at", table_name="finding", schema="agent")
    op.drop_table("finding", schema="agent")
    op.drop_index(op.f("ix_consent_request_session_id"), table_name="consent_request", schema="agent")
    op.drop_index(op.f("ix_consent_request_operation_id"), table_name="consent_request", schema="agent")
    op.drop_index("ix_consent_request_agency_id_created_at", table_name="consent_request", schema="agent")
    op.drop_table("consent_request", schema="agent")
    op.drop_index(op.f("ix_case_issue_ticket_id"), table_name="case_issue", schema="agent")
    op.drop_index(op.f("ix_case_issue_session_id"), table_name="case_issue", schema="agent")
    op.drop_index("ix_case_issue_agency_id_created_at", table_name="case_issue", schema="agent")
    op.drop_table("case_issue", schema="agent")
    op.drop_index(op.f("ix_bulk_plan_disruption_id"), table_name="bulk_plan", schema="agent")
    op.drop_table("bulk_plan", schema="agent")
