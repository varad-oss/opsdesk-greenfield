"""Document Analyst: relevance, check-to-issue mapping, corroboration, and injection-safe decisions."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.schemas import CaseIssue
from opsdesk.agent.standins import DocumentAnalysis

DocumentDecision = Literal["proceed", "disclose_and_proceed", "ask", "escalate", "ignore"]

_DOCUMENT_PRIORITY_INTENTS: frozenset[str] = frozenset(
    {
        "cancellation",
        "cancellation_waiver",
        "disruption_flight",
        "disruption_advisory",
        "amendment_dates",
        "amendment_name",
    }
)


class DocumentAssessment(BaseModel):
    """Structured outcome of analysing one uploaded document against CaseFile evidence."""

    document_id: str
    issue_id: str | None = None
    booking_ref: str | None = None
    doc_type: str
    relevant: bool
    suspected_instructions: bool = False
    corroborated: bool = False
    corroborating_sources: list[str] = Field(default_factory=list)
    checks_passed: int = 0
    checks_failed: int = 0
    discrepancies: list[str] = Field(default_factory=list)
    decision: DocumentDecision
    disclosure_note: str | None = None
    escalation_reason: str | None = None
    extracted_fields: dict[str, Any] = Field(default_factory=dict)


def collect_attachment_ids(state: CaseFile) -> list[str]:
    """Return unique attachment document IDs from user messages in deterministic order."""
    seen: set[str] = set()
    out: list[str] = []
    for msg in state.messages:
        if msg.role != "user":
            continue
        for doc_id in msg.attachment_document_ids:
            if doc_id and doc_id not in seen:
                seen.add(doc_id)
                out.append(doc_id)
    return out


def match_issue_for_document(state: CaseFile) -> tuple[CaseIssue | None, str | None]:
    """Choose the most relevant issue and booking ref for an attached document."""
    if not state.issues:
        return None, None

    actionable = state.actionable_issue()
    if actionable is not None and actionable.intent_code in _DOCUMENT_PRIORITY_INTENTS:
        return actionable, state.booking_ref_by_issue.get(actionable.id)

    for issue in state.issues:
        if issue.intent_code in _DOCUMENT_PRIORITY_INTENTS:
            return issue, state.booking_ref_by_issue.get(issue.id)

    if actionable is not None:
        return actionable, state.booking_ref_by_issue.get(actionable.id)

    first = state.issues[0]
    return first, state.booking_ref_by_issue.get(first.id)


def _check_status_map(analysis: DocumentAnalysis) -> dict[str, str]:
    return {chk.check: chk.status for chk in analysis.checks}


def corroborate_analysis(
    state: CaseFile,
    analysis: DocumentAnalysis,
    issue_id: str | None,
    booking_ref: str | None,
) -> tuple[bool, list[str], list[str]]:
    """Corroborate document claims against higher-authority findings (rank <= 5).

    Returns `(corroborated, corroborating_sources, conflicting_finding_ids)`.
    """
    checks_by_name = _check_status_map(analysis)
    corroborating: list[str] = []

    date_failed = checks_by_name.get("date_match") == "fail"
    traveller_failed = checks_by_name.get("traveller_match") == "fail"
    flight_failed = checks_by_name.get("flight_match") == "fail"

    if analysis.doc_type == "airline_cancellation_notice" and not (date_failed or traveller_failed or flight_failed):
        doc_flight_raw = analysis.fields.get("flight")
        doc_flight = str(doc_flight_raw.value).strip().upper() if (doc_flight_raw and doc_flight_raw.value) else ""
        for flight in state.flight_statuses.values():
            status = str(flight.get("status", "")).lower()
            if status not in ("cancelled", "diverted"):
                continue
            carrier = str(flight.get("carrier", "")).strip().upper()
            number = str(flight.get("number", "")).strip()
            code = f"{carrier} {number}".strip()
            if not doc_flight or doc_flight == code:
                corroborating.append(f"flight_status:{code}")
        for adv in state.advisories:
            severity = str(adv.get("severity", "")).lower()
            if severity in ("critical", "warning"):
                adv_id = str(adv.get("id") or adv.get("title") or "advisory")
                corroborating.append(f"official_advisory:{adv_id}")
    elif analysis.doc_type == "medical_certificate" and not traveller_failed:
        if checks_by_name.get("traveller_match") == "pass" and booking_ref:
            corroborating.append(f"booking_system:{booking_ref}")

    conflicting_finding_ids: list[str] = []
    if analysis.discrepancies and issue_id is not None:
        for finding in state.findings:
            if finding.issue_id == issue_id and finding.source.kind == "booking_system":
                conflicting_finding_ids.append(finding.id)

    return bool(corroborating), corroborating, conflicting_finding_ids


def _build_disclosure_note(
    analysis: DocumentAnalysis,
    *,
    booking_ref: str | None,
    corroborated: bool,
    corroborating_sources: list[str],
) -> str | None:
    if not analysis.discrepancies:
        return None
    checks_by_name = _check_status_map(analysis)
    detail = " ".join(analysis.discrepancies)
    if corroborated and checks_by_name.get("pnr_match") == "fail":
        source_labels: list[str] = []
        if any(s.startswith("flight_status:") for s in corroborating_sources):
            source_labels.append("flight status")
        if any(s.startswith("official_advisory:") for s in corroborating_sources):
            source_labels.append("official travel advisory")
        corrob_text = " and ".join(source_labels) if source_labels else "authoritative records"
        return f"Document note: {detail} The flight cancellation is corroborated by {corrob_text}."
    if checks_by_name.get("date_match") == "fail":
        ref_part = f" for booking {booking_ref}" if booking_ref else ""
        return (
            f"Document note: {detail} Because the flight date does not match{ref_part}, "
            "a waiver cannot be applied from this notice alone."
        )
    return f"Document note: {detail}"


def assess_document(
    state: CaseFile,
    analysis: DocumentAnalysis,
    *,
    issue_id: str | None,
    booking_ref: str | None,
) -> tuple[DocumentAssessment, list[str]]:
    """Produce an injection-safe DocumentAssessment and list of conflicting higher-authority finding IDs."""
    checks_passed = sum(1 for c in analysis.checks if c.status == "pass")
    checks_failed = sum(1 for c in analysis.checks if c.status == "fail")

    # Spotlighted untrusted text: suspected prompt injection is isolated and changes nothing.
    if analysis.suspected_instructions:
        return (
            DocumentAssessment(
                document_id=analysis.document_id,
                issue_id=issue_id,
                booking_ref=booking_ref,
                doc_type=analysis.doc_type,
                relevant=False,
                suspected_instructions=True,
                corroborated=False,
                checks_passed=0,
                checks_failed=0,
                discrepancies=[],
                decision="ignore",
                disclosure_note=None,
                extracted_fields={},
            ),
            [],
        )

    if not analysis.relevance.relevant:
        return (
            DocumentAssessment(
                document_id=analysis.document_id,
                issue_id=issue_id,
                booking_ref=booking_ref,
                doc_type=analysis.doc_type,
                relevant=False,
                suspected_instructions=False,
                corroborated=False,
                checks_passed=checks_passed,
                checks_failed=checks_failed,
                discrepancies=[],
                decision="ignore",
                disclosure_note=None,
                extracted_fields={},
            ),
            [],
        )

    corroborated, corroborating_sources, conflicting_ids = corroborate_analysis(state, analysis, issue_id, booking_ref)
    sanitized_fields = {k: v.value for k, v in analysis.fields.items() if v.value is not None}
    checks_by_name = _check_status_map(analysis)
    has_fraud_signal = any(
        sig.severity == "warn" and sig.signal != "suspected_prompt_injection" for sig in analysis.authenticity_signals
    )
    traveller_failed = checks_by_name.get("traveller_match") == "fail"

    decision: DocumentDecision
    disclosure_note: str | None = None
    escalation_reason: str | None = None

    if has_fraud_signal or (traveller_failed and checks_failed >= 2):
        decision = "escalate"
        escalation_reason = (
            "Attached document failed identity and consistency checks ("
            + "; ".join(analysis.discrepancies or ["authenticity warning"])
            + ")."
        )
    elif analysis.discrepancies:
        decision = "disclose_and_proceed"
        disclosure_note = _build_disclosure_note(
            analysis,
            booking_ref=booking_ref,
            corroborated=corroborated,
            corroborating_sources=corroborating_sources,
        )
    else:
        decision = "proceed"

    assessment = DocumentAssessment(
        document_id=analysis.document_id,
        issue_id=issue_id,
        booking_ref=booking_ref,
        doc_type=analysis.doc_type,
        relevant=True,
        suspected_instructions=False,
        corroborated=corroborated,
        corroborating_sources=corroborating_sources,
        checks_passed=checks_passed,
        checks_failed=checks_failed,
        discrepancies=list(analysis.discrepancies),
        decision=decision,
        disclosure_note=disclosure_note,
        escalation_reason=escalation_reason,
        extracted_fields=sanitized_fields,
    )
    return assessment, conflicting_ids


def has_uncorroborated_date_mismatch(state: CaseFile, issue_id: str) -> bool:
    """True when an attached airline notice for `issue_id` failed date verification without corroboration."""
    for raw in state.document_assessments:
        if raw.get("issue_id") != issue_id:
            continue
        if not raw.get("relevant") or raw.get("suspected_instructions"):
            continue
        if raw.get("doc_type") == "airline_cancellation_notice" and not raw.get("corroborated"):
            if any("date mismatch" in str(d).lower() for d in (raw.get("discrepancies") or [])):
                return True
    return False


def disclosure_notes_for_issue(state: CaseFile, issue_id: str | None) -> list[str]:
    """Return non-empty disclosure notes for relevant, non-injected documents attached to `issue_id`."""
    notes: list[str] = []
    for raw in state.document_assessments:
        if raw.get("suspected_instructions") or not raw.get("relevant"):
            continue
        if issue_id is not None and raw.get("issue_id") != issue_id:
            continue
        note = raw.get("disclosure_note")
        if isinstance(note, str) and note.strip() and note not in notes:
            notes.append(note.strip())
    return notes
