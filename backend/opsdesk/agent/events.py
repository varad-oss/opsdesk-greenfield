"""Events this module emits (contract §10.2), its SSE stream (§10.3), and the events it listens to."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter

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
    RunTrigger,
    Stage,
)
from opsdesk.core.events import EventPayload, Handler
from opsdesk.core.money import Money

# ---------------------------------------------------------------- domain events


class _RunEvent(EventPayload):
    run_id: str
    session_id: str | None = None
    ticket_id: str | None = None
    trigger: RunTrigger
    status: RunStatus


class AgentRunStarted(_RunEvent):
    event_type = "agent.run.started"


class AgentRunCompleted(_RunEvent):
    event_type = "agent.run.completed"


class AgentRunFailed(_RunEvent):
    event_type = "agent.run.failed"


class AgentHandoffCreated(EventPayload):
    event_type = "agent.handoff.created"
    handoff_id: str
    ticket_id: str


class AgentFollowupDue(EventPayload):
    event_type = "agent.followup.due"
    follow_up_id: str
    ticket_id: str
    check: Literal["refund_status", "waiver_answer", "reconfirmation", "custom"]


EVENTS: list[type[EventPayload]] = [
    AgentRunStarted,
    AgentRunCompleted,
    AgentRunFailed,
    AgentHandoffCreated,
    AgentFollowupDue,
]

# The resume subscriptions (supply.waiver.decided, …) arrive with M1-13.
SUBSCRIPTIONS: list[tuple[str, Handler]] = []

# ---------------------------------------------------------------- SSE stream


class RunStartedData(BaseModel):
    run_id: str
    trigger: RunTrigger


class StageChangedData(BaseModel):
    run_id: str
    stage: Stage


class DocumentAnalyzedData(BaseModel):
    document_id: str
    doc_type: str
    checks_passed: int
    checks_failed: int
    discrepancies: list[str] = Field(default_factory=list)


class OptionsPresentedData(BaseModel):
    issue_id: str
    options: list[ResolutionOption]


class RunWaitingData(BaseModel):
    run_id: str
    waiting_for: Literal["user", "supplier", "approval"]
    detail: str


class RunEndedData(BaseModel):
    run_id: str
    status: RunStatus
    cost: Money


class RunStartedEvent(BaseModel):
    event: Literal["run.started"] = "run.started"
    data: RunStartedData


class StageChangedEvent(BaseModel):
    event: Literal["stage.changed"] = "stage.changed"
    data: StageChangedData


class IssueIdentifiedEvent(BaseModel):
    event: Literal["issue.identified"] = "issue.identified"
    data: CaseIssue


class StepCompletedEvent(BaseModel):
    event: Literal["step.completed"] = "step.completed"
    data: AgentStep


class FindingAddedEvent(BaseModel):
    event: Literal["finding.added"] = "finding.added"
    data: Finding


class DocumentAnalyzedEvent(BaseModel):
    event: Literal["document.analyzed"] = "document.analyzed"
    data: DocumentAnalyzedData


class OptionsPresentedEvent(BaseModel):
    event: Literal["options.presented"] = "options.presented"
    data: OptionsPresentedData


class ConsentRequestedEvent(BaseModel):
    event: Literal["consent.requested"] = "consent.requested"
    data: ConsentRequest


class OperationUpdatedEvent(BaseModel):
    event: Literal["operation.updated"] = "operation.updated"
    data: LedgerOperation


class AssistantMessageEvent(BaseModel):
    event: Literal["assistant.message"] = "assistant.message"
    data: AgentMessage


class HandoffCreatedEvent(BaseModel):
    event: Literal["handoff.created"] = "handoff.created"
    data: HandoffBrief


class RunWaitingEvent(BaseModel):
    event: Literal["run.waiting"] = "run.waiting"
    data: RunWaitingData


class RunCompletedEvent(BaseModel):
    event: Literal["run.completed"] = "run.completed"
    data: RunEndedData


class RunFailedEvent(BaseModel):
    event: Literal["run.failed"] = "run.failed"
    data: RunEndedData


AgentStreamEvent = Annotated[
    RunStartedEvent
    | StageChangedEvent
    | IssueIdentifiedEvent
    | StepCompletedEvent
    | FindingAddedEvent
    | DocumentAnalyzedEvent
    | OptionsPresentedEvent
    | ConsentRequestedEvent
    | OperationUpdatedEvent
    | AssistantMessageEvent
    | HandoffCreatedEvent
    | RunWaitingEvent
    | RunCompletedEvent
    | RunFailedEvent,
    Field(discriminator="event"),
]

STREAM: TypeAdapter[AgentStreamEvent] = TypeAdapter(AgentStreamEvent)
STREAM_EVENT_NAMES = (
    "run.started",
    "stage.changed",
    "issue.identified",
    "step.completed",
    "finding.added",
    "document.analyzed",
    "options.presented",
    "consent.requested",
    "operation.updated",
    "assistant.message",
    "handoff.created",
    "run.waiting",
    "run.completed",
    "run.failed",
)
