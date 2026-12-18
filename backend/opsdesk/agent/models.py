"""SQLAlchemy models for the agent schema (contract §7). Nested DTO parts are jsonb, validated on write."""

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Float, Index, Integer
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from opsdesk.core.db import AgencyScoped, Base, Timestamps

SCHEMA = "agent"


def _args(table: str, *extra: Any) -> tuple[Any, ...]:
    return (*extra, Index(f"ix_{table}_agency_id_created_at", "agency_id", "created_at"), {"schema": SCHEMA})


class SessionRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "session"
    __table_args__ = _args("session")

    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(index=True)
    status: Mapped[str]
    ticket_ids: Mapped[list[str]]


class MessageRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "message"
    __table_args__ = _args("message")

    id: Mapped[str] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(index=True)
    role: Mapped[str]
    content: Mapped[str]
    attachment_document_ids: Mapped[list[str]]
    run_id: Mapped[str | None]


class RunRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "run"
    __table_args__ = _args("run")

    id: Mapped[str] = mapped_column(primary_key=True)
    session_id: Mapped[str | None] = mapped_column(index=True)
    ticket_id: Mapped[str | None] = mapped_column(index=True)
    trigger: Mapped[str]
    status: Mapped[str]
    stage: Mapped[str]
    started_at: Mapped[datetime]
    ended_at: Mapped[datetime | None]
    cost_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    model_calls: Mapped[int] = mapped_column(Integer, default=0)


class StepRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "step"
    __table_args__ = _args("step")

    id: Mapped[str] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(index=True)
    stage: Mapped[str]
    kind: Mapped[str]
    name: Mapped[str]
    summary: Mapped[str]
    status: Mapped[str]
    latency_ms: Mapped[int] = mapped_column(Integer)
    cost_minor: Mapped[int | None] = mapped_column(BigInteger)
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    at: Mapped[datetime]


class CaseIssueRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "case_issue"
    __table_args__ = _args("case_issue")

    id: Mapped[str] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    summary: Mapped[str]
    intent_code: Mapped[str]
    explicit_request: Mapped[str | None]
    entities: Mapped[dict[str, Any]]
    missing: Mapped[list[str]]
    ambiguities: Mapped[list[str]]
    ticket_id: Mapped[str | None] = mapped_column(index=True)
    status: Mapped[str]


class FindingRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "finding"
    __table_args__ = _args("finding")

    id: Mapped[str] = mapped_column(primary_key=True)
    issue_id: Mapped[str] = mapped_column(index=True)
    run_id: Mapped[str] = mapped_column(index=True)
    claim: Mapped[str]
    data: Mapped[dict[str, Any]]
    source: Mapped[dict[str, Any]]
    authority_rank: Mapped[int] = mapped_column(Integer)
    confidence: Mapped[float] = mapped_column(Float)
    conflicts_with: Mapped[list[str] | None]


class ResolutionOptionRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "resolution_option"
    __table_args__ = _args("resolution_option")

    id: Mapped[str] = mapped_column(primary_key=True)
    issue_id: Mapped[str] = mapped_column(index=True)
    run_id: Mapped[str] = mapped_column(index=True)
    kind: Mapped[str]
    title: Mapped[str]
    explanation: Mapped[str]
    quote_id: Mapped[str | None]
    charge_minor: Mapped[int | None] = mapped_column(BigInteger)
    is_requested_action: Mapped[bool]
    is_retention_offer: Mapped[bool]
    recommended: Mapped[bool]
    rank: Mapped[int] = mapped_column(Integer)
    constraints: Mapped[list[str]]


class ConsentRequestRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "consent_request"
    __table_args__ = _args("consent_request")

    id: Mapped[str] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(index=True)
    issue_id: Mapped[str]
    operation_id: Mapped[str] = mapped_column(index=True)
    quote_hash: Mapped[str]
    summary_text: Mapped[str]
    charge_minor: Mapped[int] = mapped_column(BigInteger)
    conditions_offered: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    state: Mapped[str]


class HandoffBriefRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "handoff_brief"
    __table_args__ = _args("handoff_brief")

    id: Mapped[str] = mapped_column(primary_key=True)
    ticket_id: Mapped[str] = mapped_column(index=True)
    session_id: Mapped[str | None]
    brief: Mapped[dict[str, Any]]  # the HandoffBrief DTO; its sections are only ever read whole


class FollowUpRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "follow_up"
    __table_args__ = _args("follow_up", Index("ix_follow_up_state_due_at", "state", "due_at"))

    id: Mapped[str] = mapped_column(primary_key=True)
    ticket_id: Mapped[str] = mapped_column(index=True)
    due_at: Mapped[datetime]
    check: Mapped[str]
    state: Mapped[str]
    created_by: Mapped[dict[str, Any]]
    idempotency_key: Mapped[str] = mapped_column(unique=True)


class BulkPlanRow(Timestamps, Base):
    """Spans agencies, so staff-only (RLS) rather than AgencyScoped."""

    __tablename__ = "bulk_plan"
    __table_args__ = {"schema": SCHEMA}  # noqa: RUF012

    id: Mapped[str] = mapped_column(primary_key=True)
    disruption_id: Mapped[str] = mapped_column(index=True)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    state: Mapped[str]


class WaitRow(AgencyScoped, Timestamps, Base):
    __tablename__ = "wait"
    __table_args__ = _args("wait", Index("ix_wait_correlation_key_open", "correlation_key", "resolved_at"))

    id: Mapped[str] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(index=True)
    waiting_for: Mapped[str]
    correlation_key: Mapped[str]
    resolved_at: Mapped[datetime | None]
