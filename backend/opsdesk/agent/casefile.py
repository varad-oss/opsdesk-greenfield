"""Durable CaseFile state for the multi-issue orchestrator (architecture §3)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from opsdesk.agent.schemas import (
    AgentMessage,
    AgentStep,
    CaseIssue,
    ConsentRequest,
    Finding,
    HandoffBrief,
    LedgerOperation,
    LedgerQuote,
    ResolutionOption,
    RunStatus,
    Stage,
)
from opsdesk.agent.standins import BookingSnapshot, CancellationPolicyOutput
from opsdesk.core.tenancy import Principal, Role
from opsdesk.core.time import UtcDatetime, now


class PrincipalSnapshot(BaseModel):
    user_id: str | None = None
    role: Role
    agency_id: str | None = None
    supplier_id: str | None = None
    region: str | None = None
    display_name: str

    @classmethod
    def from_principal(cls, principal: Principal) -> PrincipalSnapshot:
        return cls(
            user_id=principal.user_id,
            role=principal.role,
            agency_id=principal.agency_id,
            supplier_id=principal.supplier_id,
            region=principal.region,
            display_name=principal.display_name,
        )

    def to_principal(self) -> Principal:
        return Principal(
            user_id=self.user_id,
            role=self.role,
            agency_id=self.agency_id,
            supplier_id=self.supplier_id,
            region=self.region,
            display_name=self.display_name,
        )


class BudgetState(BaseModel):
    spent_minor: int = 0
    limit_minor: int = 2500

    @property
    def exceeded(self) -> bool:
        return self.spent_minor > self.limit_minor


class IssueContext(BaseModel):
    """Per-issue operational context gathered during resolve_context."""

    prior_tickets: list[dict[str, Any]] = Field(default_factory=list)
    open_operations: list[dict[str, Any]] = Field(default_factory=list)
    side_conversations: list[dict[str, Any]] = Field(default_factory=list)


class PlanStep(BaseModel):
    """One instantiated playbook step queued for the investigate stage."""

    id: str
    step_key: str
    issue_id: str
    playbook_id: str
    playbook_version: str
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)
    investigator: Literal["booking_policy", "supplier", "travel_conditions", "finance"] | None = None
    optional: bool = False
    depends_on: list[str] = Field(default_factory=list)
    status: Literal["pending", "done", "failed", "skipped"] = "pending"
    reason: str | None = None


class PlanAdaptationRecord(BaseModel):
    """Audit record of a plan.adapt decision (applied or ignored)."""

    issue_ordinal: int
    step_key: str
    action: Literal["skip", "add", "ignored"]
    reason: str


class CaseFile(BaseModel):
    """Typed orchestrator state that round-trips cleanly through the checkpointer."""

    session_id: str
    run_id: str
    principal: PrincipalSnapshot
    messages: list[AgentMessage] = Field(default_factory=list)
    issues: list[CaseIssue] = Field(default_factory=list)
    bookings: dict[str, BookingSnapshot] = Field(default_factory=dict)
    policies: dict[str, CancellationPolicyOutput] = Field(default_factory=dict)
    context: dict[str, IssueContext] = Field(default_factory=dict)
    plan: list[PlanStep] = Field(default_factory=list)
    plan_versions: dict[str, str] = Field(default_factory=dict)
    plan_adaptations: list[PlanAdaptationRecord] = Field(default_factory=list)
    refund_results: dict[str, dict[str, Any]] = Field(default_factory=dict)
    reconfirm_results: dict[str, dict[str, Any]] = Field(default_factory=dict)
    policy_rules: dict[str, Any] = Field(default_factory=dict)
    flight_statuses: dict[str, dict[str, Any]] = Field(default_factory=dict)
    advisories: list[dict[str, Any]] = Field(default_factory=list)
    kb_hits: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    conflicts: list[dict[str, Any]] = Field(default_factory=list)
    document_assessments: list[dict[str, Any]] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    options_by_issue: dict[str, list[ResolutionOption]] = Field(default_factory=dict)
    consent_requests: list[ConsentRequest] = Field(default_factory=list)
    operations: list[LedgerOperation] = Field(default_factory=list)
    handoffs: list[HandoffBrief] = Field(default_factory=list)
    steps: list[AgentStep] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    answered_questions: list[str] = Field(default_factory=list)

    # Per-issue resolution state
    cities_by_issue: dict[str, list[str]] = Field(default_factory=dict)
    booking_ref_by_issue: dict[str, str] = Field(default_factory=dict)
    candidates_by_issue: dict[str, list[BookingSnapshot]] = Field(default_factory=dict)
    handoff_reasons_by_issue: dict[str, str] = Field(default_factory=dict)
    confidence_by_issue: dict[str, float] = Field(default_factory=dict)
    trigger_by_issue: dict[str, str] = Field(default_factory=dict)
    tool_failure_counts: dict[str, int] = Field(default_factory=dict)

    # Active actionable & clarification pointers
    actionable_issue_id: str | None = None
    clarify_issue_id: str | None = None
    clarify_mode: Literal["disambiguate", "missing", "missing_detail"] = "disambiguate"

    stage: Stage = "understand"
    step_counter: int = 0
    started_at: UtcDatetime = Field(default_factory=now)
    budget: BudgetState = Field(default_factory=BudgetState)

    # Routing & resume state
    route: Literal["continue", "ask", "handoff", "done", "requote", "remind", "wait_external", "execute", "verify"] = (
        "continue"
    )
    final_status: RunStatus = "running"
    handoff_reason: str | None = None
    handoff_trigger: str | None = None
    verification_failed: bool = False
    clarify_answer: str | None = None
    consent_decision: dict[str, Any] | None = None
    clarify_prompted: bool = False
    consent_prompted: bool = False

    # Requote & consent-reminder tracking
    requote_round: int = 0
    prior_quote: LedgerQuote | None = None
    prior_consent_request_id: str | None = None
    requote_reason: str | None = None
    consent_remind_count: int = 0

    # Conditional consent, supplier waiver, and external-event wait state
    pending_waiver_id: str | None = None
    pending_waiver_ref: str | None = None
    waiver_outcome: Literal["approved", "declined", "info_requested"] | None = None
    waiver_conditions_text: str | None = None
    waiver_auto_execute: bool = False
    conditional_consent_conditions: list[dict[str, Any]] = Field(default_factory=list)
    waiting_external_kind: Literal["supplier", "approval", "refund_status"] | None = None
    waiting_external_key: str | None = None
    pending_approval_id: str | None = None
    approval_outcome: Literal["approved", "rejected"] | None = None
    external_event_payload: dict[str, Any] | None = None

    def get_issue(self, issue_id: str | None) -> CaseIssue | None:
        if issue_id is None:
            return None
        for issue in self.issues:
            if issue.id == issue_id:
                return issue
        return None

    def actionable_issue(self) -> CaseIssue | None:
        return self.get_issue(self.actionable_issue_id)

    def actionable_booking_ref(self) -> str | None:
        if self.actionable_issue_id is None:
            return None
        return self.booking_ref_by_issue.get(self.actionable_issue_id)
