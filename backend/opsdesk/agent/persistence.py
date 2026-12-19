"""Database persistence for agent.* tables under Postgres row-level security."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, cast

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.agent import adapters
from opsdesk.agent.models import (
    BulkPlanRow,
    CaseIssueRow,
    ConsentRequestRow,
    FindingRow,
    FollowUpRow,
    HandoffBriefRow,
    MessageRow,
    ResolutionOptionRow,
    RunRow,
    SessionRow,
    StepRow,
    WaitRow,
)
from opsdesk.agent.schemas import (
    AgentMessage,
    AgentRun,
    AgentSession,
    AgentStep,
    AssistSessionView,
    BulkPlan,
    BulkPlanItem,
    CaseIssue,
    ConsentCondition,
    ConsentRequest,
    Finding,
    FollowUp,
    HandoffBrief,
    IssueEntities,
    ResolutionOption,
    RunDetail,
    RunStatus,
    RunTrigger,
    Stage,
    WaitingFor,
)
from opsdesk.agent.standins import standin_store, using_standin_tools
from opsdesk.core import db, tenancy
from opsdesk.core.errors import ProblemError
from opsdesk.core.ids import new_id
from opsdesk.core.money import Money
from opsdesk.core.tenancy import Principal
from opsdesk.core.time import now
from opsdesk.core.types import SourceRef
from opsdesk.transactions import public as transactions_public


def _agency_for(principal: Principal, fallback: str | None = None) -> str:
    return principal.agency_id or fallback or ""


async def create_session_row(principal: Principal, session: AgentSession) -> AgentSession:
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = SessionRow(
                id=session.id,
                agency_id=session.agency_id,
                user_id=session.user_id,
                status=session.status,
                ticket_ids=list(session.ticket_ids),
                created_at=session.created_at,
                updated_at=session.created_at,
            )
            dbs.add(row)
    return session


async def update_session_status(
    principal: Principal,
    session_id: str,
    status: Literal["active", "waiting_user", "waiting_external", "closed"],
    ticket_ids: list[str] | None = None,
) -> None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = await dbs.get(SessionRow, session_id)
            if row is None:
                return
            row.status = status
            if ticket_ids is not None:
                merged = list(dict.fromkeys([*row.ticket_ids, *ticket_ids]))
                row.ticket_ids = merged


async def append_session_ticket_ids(
    principal: Principal,
    session_id: str,
    ticket_ids: list[str],
) -> None:
    """Append ticket IDs to a session without altering its current status."""
    if not ticket_ids:
        return
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = await dbs.get(SessionRow, session_id)
            if row is None:
                return
            row.ticket_ids = list(dict.fromkeys([*row.ticket_ids, *ticket_ids]))


async def list_sessions_for_user(principal: Principal) -> list[AgentSession]:
    with tenancy.use(principal):
        async with db.session() as dbs:
            stmt = select(SessionRow).where(SessionRow.user_id == principal.user_id)
            rows = (await dbs.execute(stmt)).scalars().all()
            return [_to_session(r) for r in rows]


async def get_own_session(principal: Principal, session_id: str) -> AgentSession | None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = await dbs.get(SessionRow, session_id)
            if row is None or row.user_id != principal.user_id:
                return None
            return _to_session(row)


async def add_message(principal: Principal, message: AgentMessage) -> None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            existing = await dbs.get(MessageRow, message.id)
            if existing is not None:
                return
            dbs.add(
                MessageRow(
                    id=message.id,
                    agency_id=_agency_for(principal),
                    session_id=message.session_id,
                    role=message.role,
                    content=message.content,
                    attachment_document_ids=list(message.attachment_document_ids),
                    run_id=message.run_id,
                    created_at=message.created_at,
                    updated_at=message.created_at,
                )
            )


async def upsert_run(principal: Principal, run: AgentRun, agency_id: str | None = None) -> None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = await dbs.get(RunRow, run.id)
            if row is None:
                dbs.add(
                    RunRow(
                        id=run.id,
                        agency_id=_agency_for(principal, agency_id),
                        session_id=run.session_id,
                        ticket_id=run.ticket_id,
                        trigger=run.trigger,
                        status=run.status,
                        stage=run.stage,
                        started_at=run.started_at,
                        ended_at=run.ended_at,
                        cost_minor=run.cost.amount_minor,
                        tokens_in=run.tokens_in,
                        tokens_out=run.tokens_out,
                        model_calls=run.model_calls,
                    )
                )
            else:
                row.status = run.status
                row.stage = run.stage
                row.ended_at = run.ended_at
                row.cost_minor = run.cost.amount_minor
                row.tokens_in = run.tokens_in
                row.tokens_out = run.tokens_out
                row.model_calls = run.model_calls
                if run.ticket_id is not None:
                    row.ticket_id = run.ticket_id


async def upsert_step(principal: Principal, step: AgentStep, agency_id: str | None = None) -> None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = await dbs.get(StepRow, step.id)
            sources_json = [s.model_dump(mode="json") for s in step.sources]
            if row is None:
                dbs.add(
                    StepRow(
                        id=step.id,
                        agency_id=_agency_for(principal, agency_id),
                        run_id=step.run_id,
                        stage=step.stage,
                        kind=step.kind,
                        name=step.name,
                        summary=step.summary,
                        status=step.status,
                        latency_ms=step.latency_ms,
                        cost_minor=step.cost.amount_minor if step.cost is not None else None,
                        sources=sources_json,
                        at=step.at,
                    )
                )
            else:
                row.summary = step.summary
                row.status = step.status
                row.latency_ms = step.latency_ms
                row.sources = sources_json


async def upsert_issue(principal: Principal, issue: CaseIssue) -> None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = await dbs.get(CaseIssueRow, issue.id)
            if row is None:
                dbs.add(
                    CaseIssueRow(
                        id=issue.id,
                        agency_id=_agency_for(principal),
                        session_id=issue.session_id,
                        ordinal=issue.ordinal,
                        summary=issue.summary,
                        intent_code=issue.intent_code,
                        explicit_request=issue.explicit_request,
                        entities=issue.entities.model_dump(mode="json"),
                        missing=list(issue.missing),
                        ambiguities=list(issue.ambiguities),
                        ticket_id=issue.ticket_id,
                        status=issue.status,
                    )
                )
            else:
                row.summary = issue.summary
                row.intent_code = issue.intent_code
                row.explicit_request = issue.explicit_request
                row.entities = issue.entities.model_dump(mode="json")
                row.missing = list(issue.missing)
                row.ambiguities = list(issue.ambiguities)
                row.ticket_id = issue.ticket_id
                row.status = issue.status


async def upsert_finding(principal: Principal, finding: Finding, run_id: str, agency_id: str | None = None) -> None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = await dbs.get(FindingRow, finding.id)
            conflicts = list(finding.conflicts_with) if finding.conflicts_with is not None else None
            if row is not None:
                row.claim = finding.claim
                row.data = dict(finding.data)
                row.confidence = finding.confidence
                row.conflicts_with = conflicts
                return
            dbs.add(
                FindingRow(
                    id=finding.id,
                    agency_id=_agency_for(principal, agency_id),
                    issue_id=finding.issue_id,
                    run_id=run_id,
                    claim=finding.claim,
                    data=dict(finding.data),
                    source=finding.source.model_dump(mode="json"),
                    authority_rank=finding.authority_rank,
                    confidence=finding.confidence,
                    conflicts_with=conflicts,
                )
            )


async def upsert_option(
    principal: Principal, option: ResolutionOption, run_id: str, agency_id: str | None = None
) -> None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = await dbs.get(ResolutionOptionRow, option.id)
            if row is None:
                dbs.add(
                    ResolutionOptionRow(
                        id=option.id,
                        agency_id=_agency_for(principal, agency_id),
                        issue_id=option.issue_id,
                        run_id=run_id,
                        kind=option.kind,
                        title=option.title,
                        explanation=option.explanation,
                        quote_id=option.quote_id,
                        charge_minor=option.charge.amount_minor if option.charge is not None else None,
                        is_requested_action=option.is_requested_action,
                        is_retention_offer=option.is_retention_offer,
                        recommended=option.recommended,
                        rank=option.rank,
                        constraints=list(option.constraints),
                    )
                )
            else:
                row.title = option.title
                row.explanation = option.explanation
                row.quote_id = option.quote_id
                row.charge_minor = option.charge.amount_minor if option.charge is not None else None
                row.rank = option.rank
                row.recommended = option.recommended
                row.constraints = list(option.constraints)


async def upsert_consent_request(principal: Principal, consent: ConsentRequest) -> None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = await dbs.get(ConsentRequestRow, consent.id)
            if row is None:
                dbs.add(
                    ConsentRequestRow(
                        id=consent.id,
                        agency_id=_agency_for(principal),
                        session_id=consent.session_id,
                        issue_id=consent.issue_id,
                        operation_id=consent.operation_id,
                        quote_hash=consent.quote_hash,
                        summary_text=consent.summary_text,
                        charge_minor=consent.charge.amount_minor,
                        conditions_offered=[c.model_dump(mode="json") for c in consent.conditions_offered],
                        state=consent.state,
                        created_at=consent.created_at,
                        updated_at=consent.created_at,
                    )
                )
            else:
                row.state = consent.state
                row.updated_at = now()


async def get_consent_request(principal: Principal, session_id: str, consent_request_id: str) -> ConsentRequest | None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = await dbs.get(ConsentRequestRow, consent_request_id)
            if row is None or row.session_id != session_id:
                return None
            return _to_consent(row)


async def upsert_handoff_brief(principal: Principal, brief: HandoffBrief, agency_id: str | None = None) -> None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            if await dbs.get(HandoffBriefRow, brief.id) is not None:
                return
            dbs.add(
                HandoffBriefRow(
                    id=brief.id,
                    agency_id=_agency_for(principal, agency_id),
                    ticket_id=brief.ticket_id,
                    session_id=brief.session_id,
                    brief=brief.model_dump(mode="json"),
                    created_at=brief.created_at,
                    updated_at=brief.created_at,
                )
            )


async def register_wait(principal: Principal, run_id: str, waiting_for: WaitingFor, correlation_key: str) -> str:
    with tenancy.use(principal):
        async with db.session() as dbs:
            existing = (
                (
                    await dbs.execute(
                        select(WaitRow).where(
                            WaitRow.run_id == run_id,
                            WaitRow.correlation_key == correlation_key,
                            WaitRow.resolved_at.is_(None),
                        )
                    )
                )
                .scalars()
                .first()
            )
            if existing is not None:
                return existing.id
            wait_id = new_id("wvr")
            dbs.add(
                WaitRow(
                    id=wait_id,
                    agency_id=_agency_for(principal),
                    run_id=run_id,
                    waiting_for=waiting_for,
                    correlation_key=correlation_key,
                    resolved_at=None,
                )
            )
            return wait_id


async def resolve_wait(principal: Principal, correlation_key: str, resolved_at: datetime | None = None) -> None:
    at = resolved_at or now()
    with tenancy.use(principal):
        async with db.session() as dbs:
            rows = (
                (
                    await dbs.execute(
                        select(WaitRow).where(
                            WaitRow.correlation_key == correlation_key,
                            WaitRow.resolved_at.is_(None),
                        )
                    )
                )
                .scalars()
                .all()
            )
            for row in rows:
                row.resolved_at = at


@dataclass(frozen=True)
class WaitingRunRecord:
    run_id: str
    session_id: str
    agency_id: str
    user_id: str | None
    waiting_for: str
    correlation_key: str


async def find_waiting_runs(principal: Principal, correlation_key: str) -> list[WaitingRunRecord]:
    with tenancy.use(principal):
        async with db.session() as dbs:
            stmt = (
                select(WaitRow, RunRow, SessionRow)
                .join(RunRow, WaitRow.run_id == RunRow.id)
                .join(SessionRow, RunRow.session_id == SessionRow.id)
                .where(
                    WaitRow.correlation_key == correlation_key,
                    WaitRow.resolved_at.is_(None),
                )
            )
            rows = (await dbs.execute(stmt)).all()
            return [
                WaitingRunRecord(
                    run_id=wait_row.run_id,
                    session_id=session_row.id,
                    agency_id=session_row.agency_id,
                    user_id=session_row.user_id,
                    waiting_for=wait_row.waiting_for,
                    correlation_key=wait_row.correlation_key,
                )
                for wait_row, _run_row, session_row in rows
            ]


async def find_open_waits_for_session(
    principal: Principal,
    session_id: str,
    *,
    waiting_for: WaitingFor | None = None,
) -> list[WaitingRunRecord]:
    with tenancy.use(principal):
        async with db.session() as dbs:
            stmt = (
                select(WaitRow, RunRow, SessionRow)
                .join(RunRow, WaitRow.run_id == RunRow.id)
                .join(SessionRow, RunRow.session_id == SessionRow.id)
                .where(
                    SessionRow.id == session_id,
                    WaitRow.resolved_at.is_(None),
                )
            )
            if waiting_for is not None:
                stmt = stmt.where(WaitRow.waiting_for == waiting_for)
            rows = (await dbs.execute(stmt)).all()
            return [
                WaitingRunRecord(
                    run_id=wait_row.run_id,
                    session_id=session_row.id,
                    agency_id=session_row.agency_id,
                    user_id=session_row.user_id,
                    waiting_for=wait_row.waiting_for,
                    correlation_key=wait_row.correlation_key,
                )
                for wait_row, _run_row, session_row in rows
            ]


async def upsert_follow_up(
    principal: Principal,
    follow_up: FollowUp,
    *,
    idempotency_key: str,
    agency_id: str | None = None,
) -> FollowUp:
    with tenancy.use(principal):
        async with db.session() as dbs:
            stmt = (
                pg_insert(FollowUpRow)
                .values(
                    id=follow_up.id,
                    agency_id=_agency_for(principal, agency_id),
                    ticket_id=follow_up.ticket_id,
                    due_at=follow_up.due_at,
                    check=follow_up.check,
                    state=follow_up.state,
                    created_by=dict(follow_up.created_by),
                    idempotency_key=idempotency_key,
                )
                .on_conflict_do_nothing(index_elements=["idempotency_key"])
            )
            await dbs.execute(stmt)
            row = (
                (await dbs.execute(select(FollowUpRow).where(FollowUpRow.idempotency_key == idempotency_key)))
                .scalars()
                .one()
            )
            return _to_follow_up(row)


async def update_issue_status_by_ticket(
    principal: Principal,
    ticket_id: str,
    status: Literal["open", "investigating", "awaiting_user", "awaiting_external", "resolved", "handed_off"],
) -> None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            rows = (await dbs.execute(select(CaseIssueRow).where(CaseIssueRow.ticket_id == ticket_id))).scalars().all()
            for row in rows:
                row.status = status
                row.updated_at = now()


async def get_follow_up(principal: Principal, follow_up_id: str) -> FollowUp | None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = await dbs.get(FollowUpRow, follow_up_id)
            if row is None:
                return None
            return _to_follow_up(row)


async def update_follow_up_state(
    principal: Principal,
    follow_up_id: str,
    state: Literal["scheduled", "done", "cancelled"],
) -> FollowUp | None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = await dbs.get(FollowUpRow, follow_up_id)
            if row is None:
                return None
            row.state = state
            row.updated_at = now()
            return _to_follow_up(row)


async def list_follow_ups_for_ticket(principal: Principal, ticket_id: str) -> list[FollowUp]:
    with tenancy.use(principal):
        async with db.session() as dbs:
            stmt = (
                select(FollowUpRow)
                .where(FollowUpRow.ticket_id == ticket_id)
                .order_by(FollowUpRow.due_at, FollowUpRow.id)
            )
            rows = (await dbs.execute(stmt)).scalars().all()
            return [_to_follow_up(r) for r in rows]


async def load_session_view(principal: Principal, session_id: str) -> AssistSessionView | None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            srow = await dbs.get(SessionRow, session_id)
            if srow is None or srow.user_id != principal.user_id:
                return None
            return await _assemble_view(dbs, srow)


async def _assemble_view(dbs: AsyncSession, srow: SessionRow) -> AssistSessionView:
    session_id = srow.id
    msg_rows = (
        (
            await dbs.execute(
                select(MessageRow)
                .where(MessageRow.session_id == session_id)
                .order_by(MessageRow.created_at, MessageRow.id)
            )
        )
        .scalars()
        .all()
    )
    issue_rows = (
        (
            await dbs.execute(
                select(CaseIssueRow)
                .where(CaseIssueRow.session_id == session_id)
                .order_by(CaseIssueRow.ordinal, CaseIssueRow.id)
            )
        )
        .scalars()
        .all()
    )
    issue_ids = [r.id for r in issue_rows]
    finding_rows = (
        (
            await dbs.execute(
                select(FindingRow)
                .where(FindingRow.issue_id.in_(issue_ids))
                .order_by(FindingRow.created_at, FindingRow.id)
            )
        )
        .scalars()
        .all()
        if issue_ids
        else []
    )
    option_rows = (
        (
            await dbs.execute(
                select(ResolutionOptionRow)
                .where(ResolutionOptionRow.issue_id.in_(issue_ids))
                .order_by(ResolutionOptionRow.rank, ResolutionOptionRow.id)
            )
        )
        .scalars()
        .all()
        if issue_ids
        else []
    )
    consent_rows = (
        (
            await dbs.execute(
                select(ConsentRequestRow)
                .where(ConsentRequestRow.session_id == session_id)
                .order_by(ConsentRequestRow.created_at, ConsentRequestRow.id)
            )
        )
        .scalars()
        .all()
    )
    handoff_rows = (
        (
            await dbs.execute(
                select(HandoffBriefRow)
                .where(HandoffBriefRow.session_id == session_id)
                .order_by(HandoffBriefRow.created_at, HandoffBriefRow.id)
            )
        )
        .scalars()
        .all()
    )
    ops_by_id = {op.id: op for op in standin_store().operations_for_session(session_id, srow.agency_id)}
    if not using_standin_tools():
        try:
            real_ops = await transactions_public.list_operations()
            for rop in real_ops:
                if rop.session_id == session_id:
                    adapted = adapters.to_ledger_operation(rop)
                    if adapted is not None:
                        ops_by_id[adapted.id] = adapted
        except ProblemError:
            pass
    operations = list(ops_by_id.values())
    attachment_ids = [doc_id for r in msg_rows for doc_id in r.attachment_document_ids]
    session_documents = standin_store().documents_for_ids(attachment_ids, srow.agency_id)
    return AssistSessionView(
        session=_to_session(srow),
        messages=[_to_message(r) for r in msg_rows],
        issues=[_to_issue(r) for r in issue_rows],
        findings=[_to_finding(r) for r in finding_rows],
        options=[_to_option(r) for r in option_rows],
        consent_requests=[_to_consent(r) for r in consent_rows],
        operations=operations,
        documents=session_documents,
        handoffs=[HandoffBrief.model_validate(r.brief) for r in handoff_rows],
    )


async def list_runs_filtered(
    principal: Principal,
    *,
    ticket_id: str | None = None,
    session_id: str | None = None,
    status: RunStatus | None = None,
) -> list[AgentRun]:
    with tenancy.use(principal):
        async with db.session() as dbs:
            stmt = select(RunRow)
            if ticket_id is not None:
                brief_sessions = select(HandoffBriefRow.session_id).where(
                    HandoffBriefRow.ticket_id == ticket_id,
                    HandoffBriefRow.session_id.is_not(None),
                )
                issue_sessions = select(CaseIssueRow.session_id).where(CaseIssueRow.ticket_id == ticket_id)
                stmt = stmt.where(
                    or_(
                        RunRow.ticket_id == ticket_id,
                        RunRow.session_id.in_(brief_sessions),
                        RunRow.session_id.in_(issue_sessions),
                    )
                )
            if session_id is not None:
                stmt = stmt.where(RunRow.session_id == session_id)
            if status is not None:
                stmt = stmt.where(RunRow.status == status)
            stmt = stmt.order_by(RunRow.started_at.desc())
            rows = (await dbs.execute(stmt)).scalars().all()
            return [_to_run(r) for r in rows]


async def load_run_detail(principal: Principal, run_id: str) -> RunDetail | None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = await dbs.get(RunRow, run_id)
            if row is None:
                return None
            if not principal.is_staff:
                if principal.role != "agency_user" or row.session_id is None:
                    return None
                srow = await dbs.get(SessionRow, row.session_id)
                if srow is None or srow.user_id != principal.user_id:
                    return None
            step_rows = (
                (await dbs.execute(select(StepRow).where(StepRow.run_id == run_id).order_by(StepRow.at, StepRow.id)))
                .scalars()
                .all()
            )
            finding_rows = (
                (
                    await dbs.execute(
                        select(FindingRow)
                        .where(FindingRow.run_id == run_id)
                        .order_by(FindingRow.created_at, FindingRow.id)
                    )
                )
                .scalars()
                .all()
            )
            option_rows = (
                (
                    await dbs.execute(
                        select(ResolutionOptionRow)
                        .where(ResolutionOptionRow.run_id == run_id)
                        .order_by(ResolutionOptionRow.rank, ResolutionOptionRow.id)
                    )
                )
                .scalars()
                .all()
            )
            return RunDetail(
                run=_to_run(row),
                steps=[_to_step(r) for r in step_rows],
                findings=[_to_finding(r) for r in finding_rows],
                options=[_to_option(r) for r in option_rows],
            )


async def get_brief_for_ticket(principal: Principal, ticket_id: str) -> HandoffBrief | None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = (
                (
                    await dbs.execute(
                        select(HandoffBriefRow)
                        .where(HandoffBriefRow.ticket_id == ticket_id)
                        .order_by(HandoffBriefRow.created_at.desc())
                    )
                )
                .scalars()
                .first()
            )
            if row is None:
                return None
            return HandoffBrief.model_validate(row.brief)


async def upsert_bulk_plan(principal: Principal, plan: BulkPlan) -> BulkPlan:
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = await dbs.get(BulkPlanRow, plan.id)
            items_json = [item.model_dump(mode="json") for item in plan.items]
            if row is None:
                dbs.add(
                    BulkPlanRow(
                        id=plan.id,
                        disruption_id=plan.disruption_id,
                        items=items_json,
                        state=plan.state,
                        created_at=plan.created_at,
                        updated_at=plan.created_at,
                    )
                )
            else:
                row.items = items_json
                row.state = plan.state
                row.updated_at = now()
    return plan


async def get_bulk_plan_for_disruption(principal: Principal, disruption_id: str) -> BulkPlan | None:
    with tenancy.use(principal):
        async with db.session() as dbs:
            row = (
                (
                    await dbs.execute(
                        select(BulkPlanRow)
                        .where(BulkPlanRow.disruption_id == disruption_id)
                        .order_by(BulkPlanRow.created_at.desc())
                    )
                )
                .scalars()
                .first()
            )
            if row is None:
                return None
            return _to_bulk_plan(row)


def _to_session(row: SessionRow) -> AgentSession:
    return AgentSession(
        id=row.id,
        agency_id=row.agency_id,
        user_id=row.user_id,
        status=cast(Literal["active", "waiting_user", "waiting_external", "closed"], row.status),
        ticket_ids=list(row.ticket_ids),
        created_at=row.created_at,
    )


def _to_message(row: MessageRow) -> AgentMessage:
    return AgentMessage(
        id=row.id,
        session_id=row.session_id,
        role=cast(Literal["user", "assistant", "system"], row.role),
        content=row.content,
        attachment_document_ids=list(row.attachment_document_ids),
        created_at=row.created_at,
        run_id=row.run_id,
    )


def _to_run(row: RunRow) -> AgentRun:
    return AgentRun(
        id=row.id,
        session_id=row.session_id,
        ticket_id=row.ticket_id,
        trigger=cast(RunTrigger, row.trigger),
        status=cast(RunStatus, row.status),
        stage=cast(Stage, row.stage),
        started_at=row.started_at,
        ended_at=row.ended_at,
        cost=Money(amount_minor=row.cost_minor),
        tokens_in=row.tokens_in,
        tokens_out=row.tokens_out,
        model_calls=row.model_calls,
    )


def _to_step(row: StepRow) -> AgentStep:
    return AgentStep(
        id=row.id,
        run_id=row.run_id,
        stage=cast(Stage, row.stage),
        kind=cast(Literal["llm", "tool", "decision", "guardrail"], row.kind),
        name=row.name,
        summary=row.summary,
        status=cast(Literal["ok", "error", "skipped"], row.status),
        latency_ms=row.latency_ms,
        cost=Money(amount_minor=row.cost_minor) if row.cost_minor is not None else None,
        sources=[SourceRef.model_validate(s) for s in row.sources],
        at=row.at,
    )


def _to_issue(row: CaseIssueRow) -> CaseIssue:
    return CaseIssue(
        id=row.id,
        session_id=row.session_id,
        ordinal=row.ordinal,
        summary=row.summary,
        intent_code=row.intent_code,
        explicit_request=cast(Any, row.explicit_request),
        entities=IssueEntities.model_validate(row.entities),
        missing=list(row.missing),
        ambiguities=list(row.ambiguities),
        ticket_id=row.ticket_id,
        status=cast(
            Literal["open", "investigating", "awaiting_user", "awaiting_external", "resolved", "handed_off"],
            row.status,
        ),
    )


def _to_finding(row: FindingRow) -> Finding:
    return Finding(
        id=row.id,
        issue_id=row.issue_id,
        claim=row.claim,
        data=dict(row.data),
        source=SourceRef.model_validate(row.source),
        authority_rank=row.authority_rank,
        confidence=row.confidence,
        conflicts_with=list(row.conflicts_with) if row.conflicts_with is not None else None,
    )


def _to_option(row: ResolutionOptionRow) -> ResolutionOption:
    return ResolutionOption(
        id=row.id,
        issue_id=row.issue_id,
        kind=cast(Any, row.kind),
        title=row.title,
        explanation=row.explanation,
        quote_id=row.quote_id,
        charge=Money(amount_minor=row.charge_minor) if row.charge_minor is not None else None,
        is_requested_action=row.is_requested_action,
        is_retention_offer=row.is_retention_offer,
        recommended=row.recommended,
        rank=row.rank,
        constraints=list(row.constraints),
    )


def _to_consent(row: ConsentRequestRow) -> ConsentRequest:
    return ConsentRequest(
        id=row.id,
        session_id=row.session_id,
        issue_id=row.issue_id,
        operation_id=row.operation_id,
        quote_hash=row.quote_hash,
        summary_text=row.summary_text,
        charge=Money(amount_minor=row.charge_minor),
        conditions_offered=[ConsentCondition.model_validate(c) for c in row.conditions_offered],
        state=cast(Literal["pending", "approved", "declined", "expired", "superseded"], row.state),
        created_at=row.created_at,
    )


def _to_follow_up(row: FollowUpRow) -> FollowUp:
    return FollowUp(
        id=row.id,
        ticket_id=row.ticket_id,
        due_at=row.due_at,
        check=cast(Literal["refund_status", "waiver_answer", "reconfirmation", "custom"], row.check),
        state=cast(Literal["scheduled", "done", "cancelled"], row.state),
        created_by=dict(row.created_by),
    )


def _to_bulk_plan(row: BulkPlanRow) -> BulkPlan:
    return BulkPlan(
        id=row.id,
        disruption_id=row.disruption_id,
        items=[BulkPlanItem.model_validate(item) for item in row.items],
        state=cast(Literal["draft", "approved", "executing", "done"], row.state),
        created_at=row.created_at,
    )
