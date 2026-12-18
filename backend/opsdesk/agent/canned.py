"""The canned flagship run (scenario F1, contract §16.2) that the I0/I1 stubs replay.

shortcut: fixed story whatever the user writes; replaced by the orchestrator in M1-05.
"""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from opsdesk.agent.events import (
    AgentStreamEvent,
    AssistantMessageEvent,
    ConsentRequestedEvent,
    DocumentAnalyzedData,
    DocumentAnalyzedEvent,
    FindingAddedEvent,
    HandoffCreatedEvent,
    IssueIdentifiedEvent,
    OperationUpdatedEvent,
    OptionsPresentedData,
    OptionsPresentedEvent,
    RunStartedData,
    RunStartedEvent,
    RunWaitingData,
    RunWaitingEvent,
    StageChangedData,
    StageChangedEvent,
    StepCompletedEvent,
)
from opsdesk.agent.schemas import (
    AgentMessage,
    AgentRun,
    AgentSession,
    AgentStep,
    AssistSessionView,
    Calculation,
    CaseIssue,
    ConsentCondition,
    ConsentRequest,
    Finding,
    HandoffBrief,
    IssueEntities,
    LedgerOperation,
    LedgerOperationHistory,
    LedgerQuote,
    LedgerQuoteBreakdown,
    ResolutionOption,
    Stage,
)
from opsdesk.core.ids import new_id
from opsdesk.core.money import Money
from opsdesk.core.types import SourceKind, SourceRef

AUTHORITY: dict[SourceKind, int] = {
    "opsdesk_ledger": 1,
    "booking_system": 2,
    "supplier_system": 3,
    "flight_status": 4,
    "official_advisory": 5,
    "policy_kb": 6,
    "case_history": 7,
    "uploaded_document": 8,
    "agency_statement": 9,
    "web": 10,
}

ONE_NIGHT = Money.rupees(18_400)
PAID = Money.rupees(55_200)
KAPOOR_REFUND = Money.rupees(42_750)


def quote_hash(fields: dict[str, Any]) -> str:
    """Contract §8.6: sha256 of canonical JSON (sorted keys, no whitespace, integer money)."""
    return hashlib.sha256(json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass
class CannedRun:
    run: AgentRun
    events: list[AgentStreamEvent]
    view: AssistSessionView | None = None  # set for assistant runs
    steps: list[AgentStep] = field(default_factory=list)


def f1_run(session: AgentSession, user_message: AgentMessage, run_id: str, start: datetime) -> CannedRun:
    clock = [start]

    def tick(seconds: float = 0.8) -> datetime:
        clock[0] += timedelta(seconds=seconds)
        return clock[0]

    def src(kind: SourceKind, ref: str, label: str) -> SourceRef:
        return SourceRef(kind=kind, ref=ref, label=label, as_of=start)

    events: list[AgentStreamEvent] = []
    steps: list[AgentStep] = []
    findings: list[Finding] = []

    def stage(name: Stage) -> None:
        events.append(StageChangedEvent(data=StageChangedData(run_id=run_id, stage=name)))

    def step(st: Stage, kind: str, name: str, summary: str, sources: list[SourceRef] | None = None) -> None:
        s = AgentStep(
            id=new_id("stp"),
            run_id=run_id,
            stage=st,
            kind=kind,
            name=name,
            summary=summary,
            status="ok",
            latency_ms=420 if kind == "tool" else 1800,
            sources=sources or [],
            at=tick(),
        )
        steps.append(s)
        events.append(StepCompletedEvent(data=s))

    def finding(
        issue: CaseIssue,
        claim: str,
        source: SourceRef,
        data: dict[str, Any],
        conf: float = 0.95,
        conflicts: list[str] | None = None,
    ) -> Finding:
        f = Finding(
            id=new_id("fnd"),
            issue_id=issue.id,
            claim=claim,
            data=data,
            source=source,
            authority_rank=AUTHORITY[source.kind],
            confidence=conf,
            conflicts_with=conflicts,
        )
        findings.append(f)
        events.append(FindingAddedEvent(data=f))
        return f

    events.append(RunStartedEvent(data=RunStartedData(run_id=run_id, trigger="user_message")))

    # understand
    stage("understand")
    step("understand", "llm", "nlu.parse", "Found 3 separate requests in the message")
    cancel = CaseIssue(
        id=new_id("iss"),
        session_id=session.id,
        ordinal=1,
        summary="Cancel the Rao family's Dubai hotel after SkyIndus SI 421 was cancelled (airspace closure)",
        intent_code="cancellation",
        explicit_request="cancel_booking",
        entities=IssueEntities(
            booking_refs=["TBOH-418230"], traveller_names=["Anil Rao", "Meera Rao"], flights=["SI 421"]
        ),
        status="investigating",
    )
    refund = CaseIssue(
        id=new_id("iss"),
        session_id=session.id,
        ordinal=2,
        summary="Kapoor family refund for the cancelled Phuket booking has not arrived after 9 days",
        intent_code="refund_status",
        explicit_request="refund_chase",
        entities=IssueEntities(booking_refs=["TBOH-415907"], traveller_names=["Kapoor family"]),
        status="investigating",
    )
    reconfirm = CaseIssue(
        id=new_id("iss"),
        session_id=session.id,
        ordinal=3,
        summary="Check Ms Iyer's Singapore booking next month is reconfirmed",
        intent_code="reconfirmation",
        explicit_request="information",
        entities=IssueEntities(booking_refs=["TBOH-421664"], traveller_names=["Lakshmi Iyer"]),
        status="investigating",
    )
    for issue in (cancel, refund, reconfirm):
        events.append(IssueIdentifiedEvent(data=issue.model_copy(deep=True)))

    # resolve context and plan
    stage("resolve_context")
    booking = src("booking_system", "TBOH-418230", "Booking system · TBOH-418230")
    step(
        "resolve_context",
        "tool",
        "travel.search_bookings",
        "Matched all three bookings by traveller and city",
        [booking],
    )
    stage("plan")
    step("plan", "decision", "plan.playbooks", "cancellation_waiver v1, refund_status v1, reconfirmation v1")

    # investigate (parallel in the real run)
    stage("investigate")
    policy = src("booking_system", "pol_418230", "Cancellation policy v3 · TBOH-418230")
    flight = src("flight_status", "SI421", "Flight status · SI 421")
    advisory = src("official_advisory", "adv_dxb_airspace", "Advisory · DXB/DWC airspace")
    rule = src("policy_kb", "waiver.force_majeure.airspace", "Policy · force majeure (airspace)")
    step("investigate", "tool", "travel.get_cancellation_policy", "Current tier: 1 night (₹18,400)", [policy])
    step("investigate", "tool", "travel.get_flight_status", "SI 421 cancelled: airspace restriction", [flight])
    step("investigate", "tool", "travel.get_advisories", "Critical advisory for DXB/DWC is in force", [advisory])
    step("investigate", "tool", "knowledge.get_policy_rule", "Suppliers may waive with evidence", [rule])
    finding(
        cancel,
        "Cancelling now costs 1 night (₹18,400) under the current policy tier",
        policy,
        {"tier": "1 night", "charge": ONE_NIGHT.model_dump(), "paid": PAID.model_dump()},
    )
    pnr_f = finding(
        cancel, "The booking note records flight SI 421 with PNR Q7M4TZ", booking, {"flight": "SI 421", "pnr": "Q7M4TZ"}
    )
    finding(
        cancel,
        "SkyIndus SI 421 on the check-in date is cancelled (airspace restriction)",
        flight,
        {"status": "cancelled", "reason": "airspace restriction"},
    )
    finding(
        cancel,
        "A critical advisory covers DXB and DWC airspace for the travel dates",
        advisory,
        {"severity": "critical"},
    )
    finding(
        cancel,
        "Region suppliers may waive charges when an airspace closure prevents travel; evidence required",
        rule,
        {"rule": "waiver.force_majeure.airspace"},
    )

    refund_src = src("booking_system", "RF-77120", "Refund ledger · RF-77120")
    sla = src("policy_kb", "refund.sla.days", "Policy · refund SLA 7 days")
    history = src("case_history", "OD-10988", "Prior tickets · OD-10988, OD-10941")
    step("investigate", "tool", "travel.get_refunds", "RF-77120 pending with the supplier for 9 days", [refund_src])
    step("investigate", "tool", "cases.find_tickets", "Two earlier tickets on TBOH-415907", [history])
    finding(
        refund,
        "Refund RF-77120 (₹42,750) is pending with the supplier since 9 days ago",
        refund_src,
        {"refund_ref": "RF-77120", "status": "pending_supplier", "amount": KAPOOR_REFUND.model_dump()},
    )
    finding(refund, "Refunds are due within 7 days, so this one is 2 days overdue", sla, {"sla_days": 7})
    finding(refund, "The agency already raised this twice (OD-10988, OD-10941)", history, {})

    reconf_src = src("supplier_system", "HL-55102", "Harbourlight reservations · HL-55102")
    step("investigate", "tool", "supply.reconfirm_booking", "Hotel confirmed with number HL-55102", [reconf_src])
    finding(
        reconfirm,
        "Harbourlight Hotel reconfirmed the booking (confirmation HL-55102)",
        reconf_src,
        {"status": "confirmed", "hotel_confirmation_no": "HL-55102"},
    )

    # documents
    stage("analyse_documents")
    notice = src("uploaded_document", "doc_f1_notice", "Uploaded notice · SI 421")
    step(
        "analyse_documents",
        "tool",
        "documents.analyze_document",
        "Airline cancellation notice, 1 discrepancy",
        [notice],
    )
    events.append(
        DocumentAnalyzedEvent(
            data=DocumentAnalyzedData(
                document_id=user_message.attachment_document_ids[0]
                if user_message.attachment_document_ids
                else "doc_f1_notice",
                doc_type="airline_cancellation_notice",
                checks_passed=4,
                checks_failed=1,
                discrepancies=["PNR on the notice is Q7M4T2; the booking note says Q7M4TZ"],
            )
        )
    )
    finding(
        cancel,
        "Notice confirms SI 421 cancelled for both travellers; PNR differs by one character",
        notice,
        {"pnr_notice": "Q7M4T2", "pnr_booking": "Q7M4TZ"},
        conf=0.8,
        conflicts=[pnr_f.id],
    )

    # reason
    stage("reason")
    step("reason", "guardrail", "cancellation.explicit_request_first", "Requested cancellation listed first")
    valid_until = start + timedelta(minutes=30)
    qid = new_id("qte")
    breakdown = LedgerQuoteBreakdown(charge=ONE_NIGHT, refund=PAID - ONE_NIGHT, fees=Money.zero())
    qhash = quote_hash(
        {
            "operation_type": "cancel_booking",
            "booking_ref": "TBOH-418230",
            "item_ids": ["bki_418230_h"],
            "params": {},
            "breakdown": breakdown.model_dump(mode="json"),
            "policy_version": "3",
            "conditions_text": None,
            "quote_id": qid,
        }
    )
    quote = LedgerQuote(
        id=qid,
        operation_type="cancel_booking",
        booking_ref="TBOH-418230",
        item_ids=["bki_418230_h"],
        breakdown=breakdown,
        policy_version="3",
        policy_tier_label="1 night",
        valid_until=valid_until,
        quote_hash=qhash,
        created_at=tick(),
    )
    agent_actor = {"type": "ai_agent", "display_name": "OpsDesk agent", "on_behalf_of": session.user_id}
    operation = LedgerOperation(
        id=new_id("opn"),
        session_id=session.id,
        agency_id=session.agency_id,
        type="cancel_booking",
        booking_ref="TBOH-418230",
        state="awaiting_consent",
        quote=quote,
        created_by=agent_actor,
        history=[LedgerOperationHistory(state="awaiting_consent", at=quote.created_at, actor=agent_actor)],
    )
    cancel_options = [
        ResolutionOption(
            id=new_id("rop"),
            issue_id=cancel.id,
            kind="cancel",
            title="Cancel now",
            explanation="Cancel the 3-night stay today under the current policy tier.",
            quote_id=qid,
            charge=ONE_NIGHT,
            is_requested_action=True,
            is_retention_offer=False,
            recommended=False,
            rank=1,
        ),
        ResolutionOption(
            id=new_id("rop"),
            issue_id=cancel.id,
            kind="waiver_then_cancel",
            title="Ask Azure Creek to waive the charge, then cancel",
            explanation="Send the airline notice to the hotel under the airspace force-majeure rule; if they approve, "
            "the cancellation is re-quoted and you confirm again.",
            charge=Money.zero(),
            is_requested_action=True,
            is_retention_offer=False,
            recommended=True,
            rank=2,
            constraints=["needs supplier approval"],
        ),
        ResolutionOption(
            id=new_id("rop"),
            issue_id=cancel.id,
            kind="amend_dates",
            title="Move the stay 1 day later instead",
            explanation="SkyIndus offers rebooking a day later; the hotel keeps the same rate for shifted dates.",
            charge=Money.zero(),
            is_requested_action=False,
            is_retention_offer=True,
            recommended=False,
            rank=3,
            constraints=["subject to availability"],
        ),
    ]
    refund_options = [
        ResolutionOption(
            id=new_id("rop"),
            issue_id=refund.id,
            kind="refund_chase",
            title="Chase the supplier and escalate",
            explanation="Send a refund chase to Lotus Bay and hand the case to the refunds desk with a brief.",
            is_requested_action=True,
            is_retention_offer=False,
            recommended=True,
            rank=1,
        )
    ]
    reconfirm_options = [
        ResolutionOption(
            id=new_id("rop"),
            issue_id=reconfirm.id,
            kind="reconfirm",
            title="Already reconfirmed",
            explanation="No action needed; confirmation number HL-55102.",
            is_requested_action=True,
            is_retention_offer=False,
            recommended=True,
            rank=1,
        )
    ]
    for issue, opts in ((cancel, cancel_options), (refund, refund_options), (reconfirm, reconfirm_options)):
        events.append(OptionsPresentedEvent(data=OptionsPresentedData(issue_id=issue.id, options=opts)))
    events.append(OperationUpdatedEvent(data=operation))

    # converse and consent
    stage("converse")
    consent = ConsentRequest(
        id=new_id("crq"),
        session_id=session.id,
        issue_id=cancel.id,
        operation_id=operation.id,
        quote_hash=qhash,
        summary_text="Cancel Azure Creek Hotel, Dubai (TBOH-418230): charge ₹18,400, refund ₹36,800 to your wallet.",
        charge=ONE_NIGHT,
        conditions_offered=[ConsentCondition(type="waiver_approved", value="WV pending with Azure Creek")],
        state="pending",
        created_at=tick(),
    )
    events.append(ConsentRequestedEvent(data=consent))

    refund_ticket = new_id("tkt")
    brief = HandoffBrief(
        id=new_id("hof"),
        ticket_id=refund_ticket,
        session_id=session.id,
        intent="refund_status",
        bookings=["TBOH-415907"],
        evidence=[refund_src, history],
        sources_checked=[refund_src, sla, history],
        policies=["refund.sla.days"],
        calculations=[
            Calculation(label="Refund pending", value=KAPOOR_REFUND, basis="RF-77120 in refund ledger"),
            Calculation(label="Days overdue", value="2", basis="9 days pending against a 7-day SLA"),
        ],
        actions_taken=["Checked refund ledger", "Found 2 earlier tickets"],
        current_state="Refund RF-77120 pending with Lotus Bay for 9 days",
        unresolved=["Supplier has not replied since 6 days ago"],
        recommended_next_steps=["Call Lotus Bay reservations", "Confirm a payout date with the agency"],
        confidence=0.86,
        created_at=tick(),
    )
    events.append(HandoffCreatedEvent(data=brief))
    refund.ticket_id = refund_ticket
    refund.status = "handed_off"
    reconfirm.status = "resolved"
    cancel.status = "awaiting_user"

    reply = AgentMessage(
        id=new_id("amsg"),
        session_id=session.id,
        role="assistant",
        content=(
            "I found three requests.\n"
            "1. Rao family, Azure Creek Hotel Dubai (TBOH-418230): cancelling now costs 1 night, ₹18,400, and refunds "
            "₹36,800. Because SI 421 was cancelled for the airspace closure, I can ask the hotel to waive the charge "
            "first. Note that the PNR on your notice (Q7M4T2) differs by one character from the booking (Q7M4TZ); "
            "the flight status service confirms the cancellation. Please review the consent card.\n"
            "2. Kapoor refund RF-77120 (₹42,750) is 2 days past the 7-day refund target. I have passed it to our "
            "refunds desk with the full history.\n"
            "3. Ms Iyer's Singapore booking (TBOH-421664) is reconfirmed: HL-55102."
        ),
        created_at=tick(),
        run_id=run_id,
    )
    events.append(AssistantMessageEvent(data=reply))
    events.append(
        RunWaitingEvent(data=RunWaitingData(run_id=run_id, waiting_for="user", detail="Waiting for your consent"))
    )

    run = AgentRun(
        id=run_id,
        session_id=session.id,
        trigger="user_message",
        status="waiting_user",
        stage="converse",
        started_at=start,
        cost=Money(amount_minor=412),
        tokens_in=9_800,
        tokens_out=1_450,
        model_calls=4,
    )
    view = AssistSessionView(
        session=session.model_copy(update={"status": "waiting_user", "ticket_ids": [refund_ticket]}),
        messages=[user_message, reply],
        issues=[cancel, refund, reconfirm],
        findings=findings,
        options=cancel_options + refund_options + reconfirm_options,
        consent_requests=[consent],
        operations=[operation],
        handoffs=[brief],
    )
    return CannedRun(run=run, events=events, view=view, steps=steps)
