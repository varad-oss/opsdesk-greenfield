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
    ResolutionOption,
    RunStatus,
    Stage,
)
from opsdesk.agent.standins import BookingSnapshot, CancellationPolicyOutput
from opsdesk.core.tenancy import Principal, Role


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


class CaseFile(BaseModel):
    """Typed orchestrator state that round-trips cleanly through the checkpointer."""

    session_id: str
    run_id: str
    principal: PrincipalSnapshot
    messages: list[AgentMessage] = Field(default_factory=list)
    issues: list[CaseIssue] = Field(default_factory=list)
    bookings: dict[str, BookingSnapshot] = Field(default_factory=dict)
    policies: dict[str, CancellationPolicyOutput] = Field(default_factory=dict)
    findings: list[Finding] = Field(default_factory=list)
    options_by_issue: dict[str, list[ResolutionOption]] = Field(default_factory=dict)
    consent_requests: list[ConsentRequest] = Field(default_factory=list)
    operations: list[LedgerOperation] = Field(default_factory=list)
    handoffs: list[HandoffBrief] = Field(default_factory=list)
    steps: list[AgentStep] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)

    # Per-issue resolution state
    cities_by_issue: dict[str, list[str]] = Field(default_factory=dict)
    booking_ref_by_issue: dict[str, str] = Field(default_factory=dict)
    candidates_by_issue: dict[str, list[BookingSnapshot]] = Field(default_factory=dict)
    handoff_reasons_by_issue: dict[str, str] = Field(default_factory=dict)

    # Active actionable & clarification pointers
    actionable_issue_id: str | None = None
    clarify_issue_id: str | None = None
    clarify_mode: Literal["disambiguate", "missing"] = "disambiguate"

    stage: Stage = "understand"
    step_counter: int = 0
    budget: BudgetState = Field(default_factory=BudgetState)

    # Routing & resume state
    route: Literal["continue", "ask", "handoff", "done"] = "continue"
    final_status: RunStatus = "running"
    handoff_reason: str | None = None
    clarify_answer: str | None = None
    consent_decision: dict[str, Any] | None = None
    clarify_prompted: bool = False
    consent_prompted: bool = False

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
