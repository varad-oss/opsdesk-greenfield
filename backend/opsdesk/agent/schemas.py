"""Agent DTOs (contract §8.10, §8.11, §9.3). Field names are frozen."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from opsdesk.core.money import Money
from opsdesk.core.time import UtcDatetime
from opsdesk.core.types import SourceRef

Stage = Literal[
    "understand",
    "resolve_context",
    "plan",
    "investigate",
    "analyse_documents",
    "reason",
    "converse",
    "execute",
    "verify",
    "handoff",
    "done",
]
RunTrigger = Literal["user_message", "consent", "external_event", "copilot", "follow_up", "bulk"]
RunStatus = Literal["running", "waiting_user", "waiting_external", "completed", "failed", "handed_off"]
WaitingFor = Literal["user", "supplier", "approval", "refund_status"]

# shortcut: local copies of the transactions/documents shapes (contract §8.6, §8.9) because those modules do not
# publish them yet; switch to transactions.public / documents.public types once M3 does.
OperationType = Literal[
    "cancel_booking", "cancel_item", "change_dates", "change_room", "name_correction", "apply_waiver", "issue_credit"
]
OperationState = Literal[
    "proposed",
    "quoted",
    "awaiting_consent",
    "consented",
    "awaiting_approval",
    "approved",
    "executing",
    "submitted",
    "confirmed",
    "verified",
    "failed",
    "compensating",
    "compensated",
    "expired",
    "withdrawn",
]


class AgentSession(BaseModel):
    id: str
    agency_id: str
    user_id: str
    status: Literal["active", "waiting_user", "waiting_external", "closed"]
    ticket_ids: list[str] = Field(default_factory=list)
    created_at: UtcDatetime


class AgentMessage(BaseModel):
    id: str
    session_id: str
    role: Literal["user", "assistant", "system"]
    content: str
    attachment_document_ids: list[str] = Field(default_factory=list)
    created_at: UtcDatetime
    run_id: str | None = None


class AgentRun(BaseModel):
    id: str
    session_id: str | None = None
    ticket_id: str | None = None
    trigger: RunTrigger
    status: RunStatus
    stage: Stage
    started_at: UtcDatetime
    ended_at: UtcDatetime | None = None
    cost: Money = Field(default_factory=Money.zero)
    tokens_in: int = 0
    tokens_out: int = 0
    model_calls: int = 0


class AgentStep(BaseModel):
    id: str
    run_id: str
    stage: Stage
    kind: Literal["llm", "tool", "decision", "guardrail"]
    name: str
    summary: str
    status: Literal["ok", "error", "skipped"]
    latency_ms: int
    cost: Money | None = None
    sources: list[SourceRef] = Field(default_factory=list)
    at: UtcDatetime


class IssueEntities(BaseModel):
    booking_refs: list[str] = Field(default_factory=list)
    traveller_names: list[str] = Field(default_factory=list)
    dates: list[str] = Field(default_factory=list)
    amounts: list[str] = Field(default_factory=list)
    flights: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)


class CaseIssue(BaseModel):
    id: str
    session_id: str
    ordinal: int
    summary: str
    intent_code: str
    explicit_request: OperationType | Literal["refund_chase", "information"] | None = None
    entities: IssueEntities = Field(default_factory=IssueEntities)
    missing: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    ticket_id: str | None = None
    status: Literal["open", "investigating", "awaiting_user", "awaiting_external", "resolved", "handed_off"]


class Finding(BaseModel):
    id: str
    issue_id: str
    claim: str
    data: dict[str, Any] = Field(default_factory=dict)
    source: SourceRef
    authority_rank: int = Field(ge=1, le=10)
    confidence: float = Field(ge=0, le=1)
    conflicts_with: list[str] | None = None


class ResolutionOption(BaseModel):
    id: str
    issue_id: str
    kind: Literal[
        "cancel",
        "amend_dates",
        "amend_name",
        "amend_room",
        "alternative_hotel",
        "waiver_then_cancel",
        "credit",
        "refund_chase",
        "reconfirm",
        "special_assistance",
        "escalate",
        "no_action",
    ]
    title: str
    explanation: str
    quote_id: str | None = None
    charge: Money | None = None
    is_requested_action: bool
    is_retention_offer: bool
    recommended: bool
    rank: int
    constraints: list[str] = Field(default_factory=list)


class ConsentCondition(BaseModel):
    type: Literal["max_charge", "waiver_approved"]
    value: Money | str | None = None


class ConsentRequest(BaseModel):
    id: str
    session_id: str
    issue_id: str
    operation_id: str
    quote_hash: str
    summary_text: str
    charge: Money
    conditions_offered: list[ConsentCondition] = Field(default_factory=list)
    state: Literal["pending", "approved", "declined", "expired", "superseded"]
    created_at: UtcDatetime


class Calculation(BaseModel):
    label: str
    value: Money | str
    basis: str


class HandoffBrief(BaseModel):
    id: str
    ticket_id: str
    session_id: str | None = None
    intent: str
    bookings: list[str] = Field(default_factory=list)
    evidence: list[SourceRef] = Field(default_factory=list)
    sources_checked: list[SourceRef] = Field(default_factory=list)
    policies: list[str] = Field(default_factory=list)
    calculations: list[Calculation] = Field(default_factory=list)
    actions_taken: list[str] = Field(default_factory=list)
    current_state: str
    unresolved: list[str] = Field(default_factory=list)
    recommended_next_steps: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    created_at: UtcDatetime


class FollowUp(BaseModel):
    id: str
    ticket_id: str
    due_at: UtcDatetime
    check: Literal["refund_status", "waiver_answer", "reconfirmation", "custom"]
    state: Literal["scheduled", "done", "cancelled"]
    created_by: dict[str, Any]


class AgentWait(BaseModel):
    id: str
    run_id: str
    waiting_for: WaitingFor
    correlation_key: str
    created_at: UtcDatetime
    resolved_at: UtcDatetime | None = None


class BulkPlanItem(BaseModel):
    booking_ref: str
    agency_id: str
    issue: str
    recommended_option: ResolutionOption
    quote_id: str | None = None
    outreach_draft: str


class BulkPlan(BaseModel):
    id: str
    disruption_id: str
    items: list[BulkPlanItem]
    state: Literal["draft", "approved", "executing", "done"]
    created_at: UtcDatetime


class EvalSummary(BaseModel):
    run_id: str
    mode: Literal["scripted", "replay", "live"]
    scenarios: int
    pass_rate: float
    pass_k: float | None = None
    k: int | None = None
    hard_violations: dict[str, int]
    issue_f1: float
    avg_cost_per_resolved: Money
    latency_p50_s: float
    latency_p95_s: float
    created_at: UtcDatetime


class LedgerQuoteBreakdown(BaseModel):
    charge: Money
    refund: Money
    fees: Money
    waiver_applied: str | None = None


class LedgerQuote(BaseModel):
    """`transactions.Quote` (contract §8.6) as the assistant shows it."""

    id: str
    operation_type: OperationType
    booking_ref: str
    item_ids: list[str]
    params: dict[str, Any] = Field(default_factory=dict)
    breakdown: LedgerQuoteBreakdown
    policy_version: str
    policy_tier_label: str
    conditions_text: str | None = None
    valid_until: UtcDatetime
    quote_hash: str
    created_at: UtcDatetime


class LedgerOperationHistory(BaseModel):
    state: OperationState
    at: UtcDatetime
    actor: dict[str, Any]
    note: str | None = None


class LedgerOperation(BaseModel):
    """`transactions.Operation` (contract §8.6) as the assistant shows it."""

    id: str
    ticket_id: str | None = None
    session_id: str | None = None
    agency_id: str
    type: OperationType
    booking_ref: str
    state: OperationState
    quote: LedgerQuote
    consent_id: str | None = None
    approval_id: str | None = None
    external_ref: str | None = None
    refund_ref: str | None = None
    last_error: dict[str, Any] | None = None
    attempts: int = 0
    created_by: dict[str, Any]
    history: list[LedgerOperationHistory] = Field(default_factory=list)


class AssistDocument(BaseModel):
    """`documents.Document` (contract §8.9) as the assistant shows it."""

    id: str
    agency_id: str
    uploaded_by: str
    filename: str
    mime: str
    size_bytes: int
    sha256: str
    status: Literal["uploaded", "analyzing", "analyzed", "failed"]
    created_at: UtcDatetime


class AssistSessionView(BaseModel):
    session: AgentSession
    messages: list[AgentMessage] = Field(default_factory=list)
    issues: list[CaseIssue] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    options: list[ResolutionOption] = Field(default_factory=list)
    consent_requests: list[ConsentRequest] = Field(default_factory=list)
    operations: list[LedgerOperation] = Field(default_factory=list)
    documents: list[AssistDocument] = Field(default_factory=list)
    handoffs: list[HandoffBrief] = Field(default_factory=list)


class RunDetail(BaseModel):
    run: AgentRun
    steps: list[AgentStep] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    options: list[ResolutionOption] = Field(default_factory=list)


# ---------------------------------------------------------------- request bodies


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewSession(_Body):
    pass


class NewAgentMessage(_Body):
    content: str = Field(min_length=1, max_length=8000)
    attachment_document_ids: list[str] = Field(default_factory=list, max_length=10)


class MessageAccepted(BaseModel):
    message: AgentMessage
    run_id: str


class ConsentDecision(_Body):
    consent_request_id: str
    quote_hash: str = Field(min_length=8, max_length=128)
    decision: Literal["approved", "declined"]
    conditions: list[ConsentCondition] | None = None


class CopilotAsk(_Body):
    ask: Literal["summarize", "next_best_action", "draft_reply", "investigate"]


class RunStarted(BaseModel):
    run_id: str
