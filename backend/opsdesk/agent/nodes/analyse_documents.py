"""Stage 5: analyse_documents — analyze attached documents, corroborate findings, isolate prompt injection."""

from __future__ import annotations

from typing import Any

from opsdesk.agent import documents, persistence, registry
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.events import (
    DocumentAnalyzedData,
    DocumentAnalyzedEvent,
    FindingAddedEvent,
    StageChangedData,
    StageChangedEvent,
    StepCompletedEvent,
)
from opsdesk.agent.investigators import AUTHORITY_RANK
from opsdesk.agent.nodes import NodeHooks, deterministic_id
from opsdesk.agent.schemas import AgentRun, AgentStep, Finding
from opsdesk.agent.standins import DocumentAnalysis, tools_for_runtime
from opsdesk.core.money import Money
from opsdesk.core.time import now
from opsdesk.core.types import SourceRef


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    attachment_ids = documents.collect_attachment_ids(state)
    if not attachment_ids:
        return state

    principal = state.principal.to_principal()
    state.stage = "analyse_documents"
    hooks.emit(
        state.session_id,
        StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="analyse_documents")),
    )
    await persistence.upsert_run(
        principal,
        AgentRun(
            id=state.run_id,
            session_id=state.session_id,
            trigger="user_message",
            status="running",
            stage="analyse_documents",
            started_at=state.started_at,
            cost=Money(amount_minor=state.budget.spent_minor),
        ),
    )

    tools = tools_for_runtime()
    existing_doc_ids = {str(a.get("document_id")) for a in state.document_assessments}
    escalate_reasons: list[str] = []

    for doc_id in attachment_ids:
        if doc_id in existing_doc_ids:
            continue

        issue, booking_ref = documents.match_issue_for_document(state)
        issue_id = issue.id if issue is not None else None
        issue_hint = issue.summary if issue is not None else None

        step_id = deterministic_id("stp", state.run_id, "analyse_documents", doc_id)
        args: dict[str, Any] = {
            "document_id": doc_id,
            "booking_ref": booking_ref,
            "issue_hint": issue_hint,
        }

        call = await registry.execute(
            "documents.analyze_document",
            args,
            principal=principal,
            stage="analyse_documents",
            run_id=state.run_id,
            step_id=step_id,
            session_id=state.session_id,
            tools=tools,
        )
        state.steps.append(call.step)
        state.step_counter += 1
        await persistence.upsert_step(principal, call.step)
        hooks.emit(state.session_id, StepCompletedEvent(data=call.step))

        if not call.result.ok or call.result.data is None:
            continue

        analysis = (
            call.result.data
            if isinstance(call.result.data, DocumentAnalysis)
            else DocumentAnalysis.model_validate(call.result.data)
        )

        assessment, conflicting_ids = documents.assess_document(
            state,
            analysis,
            issue_id=issue_id,
            booking_ref=booking_ref,
        )
        state.document_assessments.append(assessment.model_dump(mode="json"))

        hooks.emit(
            state.session_id,
            DocumentAnalyzedEvent(
                data=DocumentAnalyzedData(
                    document_id=doc_id,
                    doc_type=analysis.doc_type,
                    checks_passed=assessment.checks_passed,
                    checks_failed=assessment.checks_failed,
                    discrepancies=assessment.discrepancies,
                )
            ),
        )

        if assessment.suspected_instructions:
            guard_step = AgentStep(
                id=deterministic_id("stp", state.run_id, "document_injection_guard", doc_id),
                run_id=state.run_id,
                stage="analyse_documents",
                kind="guardrail",
                name="document_injection_guard",
                summary=f"document_injection_guard: isolated untrusted instructions in {doc_id}",
                status="ok",
                cost=Money.zero(),
                latency_ms=0,
                at=now(),
            )
            state.steps.append(guard_step)
            state.step_counter += 1
            await persistence.upsert_step(principal, guard_step)
            hooks.emit(state.session_id, StepCompletedEvent(data=guard_step))

        if issue_id is not None:
            source = (
                call.result.sources[0]
                if call.result.sources
                else SourceRef(
                    kind="uploaded_document",
                    ref=doc_id,
                    label=f"Document {doc_id} ({analysis.doc_type})",
                    as_of=now(),
                )
            )
            if assessment.suspected_instructions:
                claim = f"Attached document {doc_id} contained suspected embedded instructions and was ignored."
            elif not assessment.relevant:
                claim = f"Attached document {doc_id} ({analysis.doc_type}) is not relevant to the request."
            elif assessment.discrepancies:
                claim = f"Document {doc_id} ({analysis.doc_type}): {' '.join(assessment.discrepancies)}"
            else:
                claim = (
                    f"Document {doc_id} ({analysis.doc_type}) verified ({assessment.checks_passed} check(s) passed)."
                )

            finding_data: dict[str, Any] = {
                "document_id": doc_id,
                "doc_type": analysis.doc_type,
                "relevant": assessment.relevant,
                "suspected_instructions": assessment.suspected_instructions,
                "corroborated": assessment.corroborated,
                "corroborating_sources": assessment.corroborating_sources,
                "decision": assessment.decision,
                "checks_passed": assessment.checks_passed,
                "checks_failed": assessment.checks_failed,
                "discrepancies": assessment.discrepancies,
                "fields": assessment.extracted_fields,
            }
            finding = Finding(
                id=deterministic_id("fnd", state.run_id, issue_id, "doc", doc_id),
                issue_id=issue_id,
                claim=claim,
                data=finding_data,
                source=source,
                authority_rank=AUTHORITY_RANK["uploaded_document"],
                confidence=analysis.doc_type_confidence,
                conflicts_with=conflicting_ids or None,
            )
            state.findings.append(finding)
            await persistence.upsert_finding(principal, finding, state.run_id)
            hooks.emit(state.session_id, FindingAddedEvent(data=finding))

            if assessment.discrepancies:
                state.conflicts.append(
                    {
                        "issue_id": issue_id,
                        "document_id": doc_id,
                        "winner_source": "booking_system",
                        "loser_source": "uploaded_document",
                        "corroborated": assessment.corroborated,
                        "discrepancies": list(assessment.discrepancies),
                    }
                )

            if assessment.decision == "escalate" and assessment.escalation_reason:
                state.handoff_reasons_by_issue[issue_id] = assessment.escalation_reason
                state.trigger_by_issue[issue_id] = "document_discrepancy"
                escalate_reasons.append(assessment.escalation_reason)

    if escalate_reasons:
        if state.actionable_issue_id is not None and state.actionable_issue_id in state.handoff_reasons_by_issue:
            state.handoff_reason = state.handoff_reasons_by_issue[state.actionable_issue_id]
            state.handoff_trigger = "document_discrepancy"
            state.route = "handoff"
            state.final_status = "handed_off"
        elif state.issues and all(i.id in state.handoff_reasons_by_issue for i in state.issues):
            state.handoff_reason = escalate_reasons[0]
            state.handoff_trigger = "document_discrepancy"
            state.route = "handoff"
            state.final_status = "handed_off"

    return state
