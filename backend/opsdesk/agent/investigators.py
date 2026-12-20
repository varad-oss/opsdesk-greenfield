"""Parallel read-only specialist investigators with caps, authority ranks, and conflict resolution.

Implements M1-10 (architecture §2.2, §4 Stage 3; contract §11.1, §11.3):
- Four named read-only specialists: booking_policy, supplier, travel_conditions, finance.
- Each specialist has a narrow read/compute tool allowlist and refuses out-of-toolset or mutating calls.
- Per-investigator caps: <= 5 tool calls and <= 20 s time budget.
- Every Finding carries a SourceRef and exact Contract §11.3 authority_rank (1..10, lower wins).
- Conflicts between findings on the same issue are never silently dropped: both findings record
  `conflicts_with`, the lower authority_rank wins for decisions, and a decision step records what differed.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel

from opsdesk.agent import adapters, registry
from opsdesk.agent.casefile import CaseFile, PlanStep
from opsdesk.agent.nodes import deterministic_id, format_inr
from opsdesk.agent.schemas import AgentStep, Finding
from opsdesk.agent.standins import BookingSnapshot
from opsdesk.core.money import Money
from opsdesk.core.tenancy import Principal
from opsdesk.core.time import UtcDatetime, now
from opsdesk.core.tools import ToolSpec
from opsdesk.core.types import SourceKind, SourceRef

InvestigatorName = Literal["booking_policy", "supplier", "travel_conditions", "finance"]

MAX_TOOL_CALLS_PER_INVESTIGATOR = 5
INVESTIGATOR_TIMEOUT_S = 20.0

# Contract §11.3: lower rank wins when two findings conflict.
AUTHORITY_RANK: dict[SourceKind, int] = {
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


def authority_rank(kind: SourceKind | str) -> int:
    """Return Contract §11.3 authority rank (1..10, lower wins)."""
    return AUTHORITY_RANK.get(kind, 6)  # type: ignore[arg-type]


@dataclass(frozen=True)
class InvestigatorSpec:
    name: InvestigatorName
    description: str
    allowed_tools: frozenset[str]
    max_calls: int = MAX_TOOL_CALLS_PER_INVESTIGATOR
    timeout_s: float = INVESTIGATOR_TIMEOUT_S


INVESTIGATORS: dict[InvestigatorName, InvestigatorSpec] = {
    "booking_policy": InvestigatorSpec(
        name="booking_policy",
        description="Booking details, cancellation policy tiers, and policy knowledge base.",
        allowed_tools=frozenset(
            {
                "travel.get_booking",
                "travel.get_cancellation_policy",
                "knowledge.get_policy_rule",
                "knowledge.search",
            }
        ),
    ),
    "supplier": InvestigatorSpec(
        name="supplier",
        description="Supplier side conversations, reconfirmations, and waiver status.",
        allowed_tools=frozenset(
            {
                "supply.list_side_conversations",
                "supply.reconfirm_booking",
                "supply.get_waiver",
            }
        ),
    ),
    "travel_conditions": InvestigatorSpec(
        name="travel_conditions",
        description="Flight status and official travel or airspace advisories.",
        allowed_tools=frozenset(
            {
                "travel.get_flight_status",
                "travel.get_advisories",
            }
        ),
    ),
    "finance": InvestigatorSpec(
        name="finance",
        description="Booking payments, refund status, and refund policy rules.",
        allowed_tools=frozenset(
            {
                "travel.get_payments",
                "travel.get_refunds",
                "knowledge.get_policy_rule",
            }
        ),
    ),
}

_FINANCE_INTENTS = frozenset({"refund_status", "refund_dispute", "payment_issue"})
_TRAVEL_CONDITION_INTENTS = frozenset({"cancellation_waiver", "cancellation", "disruption", "rebooking", "amendment"})
_FLIGHT_ENTITY_RE = re.compile(r"(?<![A-Za-z0-9-])([A-Z]{2})\s?(\d{2,4})(?![A-Za-z0-9-])")
_FLIGHT_TEXT_RE = re.compile(r"(?<![A-Za-z0-9-])([A-Z]{2})\s?(\d{3,4})(?![A-Za-z0-9-])")
_ROUTE_PAIR_RE = re.compile(r"\b([A-Z]{3})-([A-Z]{3})\b")
_NON_CARRIER_PREFIXES = frozenset(
    {"RF", "HL", "OD", "PN", "ID", "RS", "IN", "NO", "ON", "AT", "BY", "TO", "PM", "AM", "HR", "US", "UK", "EU"}
)

_CITY_TO_AIRPORT: dict[str, str] = {
    "dubai": "DXB",
    "abu dhabi": "AUH",
    "singapore": "SIN",
    "phuket": "HKT",
    "mumbai": "BOM",
    "delhi": "DEL",
    "new delhi": "DEL",
    "london": "LHR",
    "bangkok": "BKK",
    "doha": "DOH",
    "riyadh": "RUH",
}


def investigator_for_step(step: PlanStep, intent_code: str | None = None) -> InvestigatorName:
    """Resolve which read-only specialist owns a PlanStep."""
    if step.investigator is not None:
        return step.investigator
    tool = step.tool
    if tool == "knowledge.get_policy_rule" and intent_code in _FINANCE_INTENTS:
        return "finance"
    for name, spec in INVESTIGATORS.items():
        if tool in spec.allowed_tools:
            return name
    return "booking_policy"


def _extract_flights(entity_flights: list[str], free_texts: list[str]) -> list[tuple[str, str]]:
    """Extract (carrier, number) pairs from structured flight entities and case-sensitive free text."""
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str]] = []
    for text in entity_flights:
        for carrier, number in _FLIGHT_ENTITY_RE.findall(text.upper()):
            if carrier in _NON_CARRIER_PREFIXES:
                continue
            pair = (carrier, number)
            if pair not in seen:
                seen.add(pair)
                out.append(pair)
    for text in free_texts:
        # Match case-sensitively on uppercase 2-letter IATA codes + 3-4 digits so prose like 'in 48 hours' never fires.
        for carrier, number in _FLIGHT_TEXT_RE.findall(text):
            if carrier in _NON_CARRIER_PREFIXES:
                continue
            pair = (carrier, number)
            if pair not in seen:
                seen.add(pair)
                out.append(pair)
    return out


def _extract_airports(city: str | None, texts: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    if city:
        airport = _CITY_TO_AIRPORT.get(city.strip().lower())
        if airport:
            seen.add(airport)
            out.append(airport)
    for text in texts:
        # Match case-sensitively so lowercase hyphenated prose ('one-way', 'pre-tax') never matches as IATA codes.
        for _, dest in _ROUTE_PAIR_RE.findall(text):
            if dest not in seen:
                seen.add(dest)
                out.append(dest)
    return out


def synthesize_travel_condition_steps(state: CaseFile) -> list[PlanStep]:
    """Build optional travel_conditions PlanSteps from flight/airport cues without altering playbooks."""
    existing_ids = {s.id for s in state.plan}
    existing_keys = {(s.issue_id, s.tool, tuple(sorted(s.args.items()))) for s in state.plan}
    added: list[PlanStep] = []

    for issue in state.issues:
        booking_ref = state.booking_ref_by_issue.get(issue.id)
        booking = state.bookings.get(booking_ref) if booking_ref else None
        should_check = issue.intent_code in _TRAVEL_CONDITION_INTENTS or bool(issue.entities.flights)
        if not should_check:
            continue

        free_texts: list[str] = []
        if booking and booking.note:
            free_texts.append(booking.note)
        if issue.summary:
            free_texts.append(issue.summary)

        flights = _extract_flights(issue.entities.flights, free_texts)
        texts: list[str] = [*issue.entities.flights, *free_texts]
        for carrier, number in flights:
            flight_date = booking.check_in.date().isoformat() if booking is not None else now().date().isoformat()
            args: dict[str, Any] = {"carrier": carrier, "number": number, "date": flight_date}
            step_key = f"flight_status_{carrier.lower()}_{number}"
            step_id = deterministic_id("pst", state.run_id, issue.id, step_key)
            dedup_key = (issue.id, "travel.get_flight_status", tuple(sorted(args.items())))
            if step_id in existing_ids or dedup_key in existing_keys:
                continue
            existing_ids.add(step_id)
            existing_keys.add(dedup_key)
            added.append(
                PlanStep(
                    id=step_id,
                    step_key=step_key,
                    issue_id=issue.id,
                    playbook_id="travel_conditions",
                    playbook_version="v1",
                    tool="travel.get_flight_status",
                    args=args,
                    investigator="travel_conditions",
                    optional=True,
                )
            )

        airports = _extract_airports(booking.city if booking else None, texts)
        for airport in airports:
            args = {"airport": airport}
            step_key = f"advisories_{airport.lower()}"
            step_id = deterministic_id("pst", state.run_id, issue.id, step_key)
            dedup_key = (issue.id, "travel.get_advisories", tuple(sorted(args.items())))
            if step_id in existing_ids or dedup_key in existing_keys:
                continue
            existing_ids.add(step_id)
            existing_keys.add(dedup_key)
            added.append(
                PlanStep(
                    id=step_id,
                    step_key=step_key,
                    issue_id=issue.id,
                    playbook_id="travel_conditions",
                    playbook_version="v1",
                    tool="travel.get_advisories",
                    args=args,
                    investigator="travel_conditions",
                    optional=True,
                )
            )

    return added


@dataclass
class StepOutcome:
    step: PlanStep
    status: Literal["done", "failed", "skipped"]
    reason: str | None = None
    data: Any = None
    sources: list[SourceRef] = field(default_factory=list)
    as_of: UtcDatetime | None = None
    error_code: str | None = None
    finding: Finding | None = None
    agent_step: AgentStep | None = None


@dataclass
class InvestigatorRunResult:
    investigator: InvestigatorName
    issue_id: str
    calls_used: int
    outcomes: list[StepOutcome] = field(default_factory=list)
    guardrail_steps: list[AgentStep] = field(default_factory=list)
    timed_out: bool = False
    cap_reached: bool = False


def build_finding_from_step(
    *,
    run_id: str,
    step: PlanStep,
    booking_ref: str,
    data: Any,
    sources: list[SourceRef],
    as_of: UtcDatetime,
    booking: BookingSnapshot | None = None,
) -> Finding | None:
    """Turn a read-only tool output into a sourced Finding with exact Contract §11.3 authority_rank."""
    issue_id = step.issue_id

    policy = adapters.to_policy_output(data, booking_ref=booking_ref, booking=booking)
    if policy is not None:
        source = (
            sources[0]
            if sources
            else SourceRef(
                kind="booking_system",
                ref=policy.booking_ref,
                label=f"Cancellation policy for {policy.booking_ref}",
                as_of=as_of,
            )
        )
        return Finding(
            id=deterministic_id("fnd", run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=(
                f"Booking {policy.booking_ref} is in the '{policy.current_tier.label}' cancellation tier "
                f"(charge {format_inr(policy.current_tier.charge)})."
            ),
            data={
                "booking_ref": policy.booking_ref,
                "policy_version": policy.policy_version,
                "current_tier": policy.current_tier.label,
                "charge": policy.current_tier.charge.model_dump(),
                "hours_until_check_in": policy.hours_until_check_in,
                "lcd": policy.lcd.isoformat(),
            },
            source=source,
            authority_rank=authority_rank(source.kind),
            confidence=1.0,
        )

    payments = adapters.to_payments_list(data)
    if payments is not None:
        source = (
            sources[0]
            if sources
            else SourceRef(kind="booking_system", ref=booking_ref, label=f"Payments for {booking_ref}", as_of=as_of)
        )
        total_minor = sum(int((p.get("amount") or {}).get("amount_minor", 0)) for p in payments)
        return Finding(
            id=deterministic_id("fnd", run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=(
                f"Booking {booking_ref} has {len(payments)} payment record(s) "
                f"totalling {format_inr(Money(amount_minor=total_minor))}."
            ),
            data={"booking_ref": booking_ref, "payments": payments},
            source=source,
            authority_rank=authority_rank(source.kind),
            confidence=1.0,
        )

    refunds = adapters.to_refunds_list(data)
    if refunds is not None:
        source = (
            sources[0]
            if sources
            else SourceRef(kind="booking_system", ref=booking_ref, label=f"Refunds for {booking_ref}", as_of=as_of)
        )
        if refunds:
            rf = refunds[0]
            rf_amt = rf.get("amount")
            amt_money = Money.model_validate(rf_amt) if isinstance(rf_amt, dict) else Money.zero()
            claim = (
                f"Refund {rf.get('ref', '')} for {rf.get('booking_ref', booking_ref)} ({format_inr(amt_money)}) "
                f"is {rf.get('status', 'processing')} ({rf.get('age_days', 0)} days since initiation)."
            )
        else:
            claim = f"No refund record found for booking {booking_ref}."
        return Finding(
            id=deterministic_id("fnd", run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=claim,
            data={"booking_ref": booking_ref, "refunds": refunds},
            source=source,
            authority_rank=authority_rank(source.kind),
            confidence=1.0,
        )

    policy_rule = adapters.to_policy_rule_snapshot(data)
    if policy_rule is not None:
        source = (
            sources[0]
            if sources
            else SourceRef(kind="policy_kb", ref=policy_rule.code, label=f"Policy rule {policy_rule.code}", as_of=as_of)
        )
        return Finding(
            id=deterministic_id("fnd", run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=f"Policy rule {policy_rule.code} = {policy_rule.value}: {policy_rule.summary}",
            data={"code": policy_rule.code, "value": policy_rule.value, "version": policy_rule.version},
            source=source,
            authority_rank=authority_rank(source.kind),
            confidence=1.0,
        )

    convs = adapters.to_side_conversations_list(data)
    if convs is not None:
        source = (
            sources[0]
            if sources
            else SourceRef(
                kind="supplier_system",
                ref=booking_ref,
                label=f"Side conversations for {booking_ref}",
                as_of=as_of,
            )
        )
        safe_convs = [
            {
                "status": c.get("status"),
                "hours_since_supplier_reply": c.get("hours_since_supplier_reply"),
            }
            for c in convs
        ]
        return Finding(
            id=deterministic_id("fnd", run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=f"Found {len(convs)} supplier side conversation(s) for {booking_ref}.",
            data={"booking_ref": booking_ref, "count": len(convs), "conversations": safe_convs},
            source=source,
            authority_rank=authority_rank(source.kind),
            confidence=1.0,
        )

    reconf = adapters.to_reconfirm_dict(data, booking_ref=booking_ref, booking=booking)
    if reconf is not None:
        conf_no = reconf.get("hotel_confirmation_no")
        bref = str(reconf.get("booking_ref") or booking_ref)
        source = (
            sources[0]
            if sources
            else SourceRef(
                kind="supplier_system",
                ref=str(conf_no or bref),
                label=f"Reconfirmation for {bref}",
                as_of=as_of,
            )
        )
        conf_note = f" (hotel confirmation {conf_no})" if conf_no else ""
        return Finding(
            id=deterministic_id("fnd", run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=f"Booking {bref} at {reconf.get('hotel', '')} is {reconf.get('status', 'pending')}{conf_note}.",
            data=reconf,
            source=source,
            authority_rank=authority_rank(source.kind),
            confidence=1.0,
        )

    snap = adapters.to_booking_snapshot(data)
    if snap is not None:
        source = (
            sources[0]
            if sources
            else SourceRef(kind="booking_system", ref=snap.ref, label=f"Booking {snap.ref}", as_of=as_of)
        )
        return Finding(
            id=deterministic_id("fnd", run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=f"Booking {snap.ref} ({snap.hotel}, {snap.city}) status is {snap.status}.",
            data={"booking_ref": snap.ref, "hotel": snap.hotel, "city": snap.city, "status": snap.status},
            source=source,
            authority_rank=authority_rank(source.kind),
            confidence=1.0,
        )

    flight = adapters.to_flight_dict(data)
    if flight is not None:
        carrier = str(flight.get("carrier", "")).upper()
        number = str(flight.get("number", ""))
        fdate = str(flight.get("date", ""))
        fstatus = str(flight.get("status", ""))
        flight_code = f"{carrier} {number}"
        source = (
            sources[0]
            if sources
            else SourceRef(
                kind="flight_status",
                ref=f"{carrier}{number}:{fdate}",
                label=f"Flight {flight_code} status ({fstatus})",
                as_of=as_of,
            )
        )
        reason_note = f" due to {flight['reason']}" if flight.get("reason") else ""
        rebook_opts = flight.get("rebooking_options") or []
        rebook_note = f"; rebooking options: {', '.join(str(o) for o in rebook_opts)}" if rebook_opts else ""
        return Finding(
            id=deterministic_id("fnd", run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=f"Flight {flight_code} on {fdate} is {fstatus}{reason_note}{rebook_note}.",
            data=flight,
            source=source,
            authority_rank=authority_rank(source.kind),
            confidence=1.0,
        )

    advisories = adapters.to_advisories_list(data)
    if advisories is not None:
        if not advisories:
            return None
        adv = advisories[0]
        source = (
            sources[0]
            if sources
            else SourceRef(
                kind="official_advisory",
                ref=str(adv.get("id", "")),
                label=f"Advisory {adv.get('id', '')} ({adv.get('severity', '')})",
                as_of=as_of,
            )
        )
        extra = f" (+{len(advisories) - 1} more)" if len(advisories) > 1 else ""
        issuer = adv.get("issuer") or adv.get("region") or "official"
        return Finding(
            id=deterministic_id("fnd", run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=(
                f"Official advisory ({adv.get('severity', '')}, {issuer}): "
                f"{adv.get('title', '')} — {adv.get('summary', '')}{extra}"
            ),
            data={"advisories": advisories},
            source=source,
            authority_rank=authority_rank(source.kind),
            confidence=1.0,
        )

    kb_hits = adapters.to_kb_hits_list(data)
    if kb_hits is not None:
        if not kb_hits:
            return None
        top = kb_hits[0]
        top_title = str(top.get("title") or "")
        top_section = str(top.get("section") or "")
        top_version = str(top.get("version") or "")
        top_text = str(top.get("text") or "")
        raw_score = top.get("score", 1.0)
        top_score = float(raw_score) if isinstance(raw_score, (int, float)) and not isinstance(raw_score, bool) else 1.0
        source = (
            sources[0]
            if sources
            else SourceRef(
                kind="policy_kb",
                ref=top_section,
                label=f"KB {top_title} ({top_version})",
                as_of=as_of,
            )
        )
        return Finding(
            id=deterministic_id("fnd", run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=f"KB policy {top_title} ({top_section}, {top_version}): {top_text}",
            data={"hits": kb_hits},
            source=source,
            authority_rank=authority_rank(source.kind),
            confidence=min(1.0, max(0.0, top_score)),
        )

    if sources:
        source = sources[0]
        payload = data.model_dump(mode="json") if isinstance(data, BaseModel) else {"value": data}
        return Finding(
            id=deterministic_id("fnd", run_id, issue_id, step.step_key),
            issue_id=issue_id,
            claim=f"Tool {step.tool} returned evidence from {source.label}.",
            data=payload if isinstance(payload, dict) else {"value": payload},
            source=source,
            authority_rank=authority_rank(source.kind),
            confidence=1.0,
        )

    return None


async def run_investigator(
    spec: InvestigatorSpec,
    steps: list[PlanStep],
    *,
    issue_id: str,
    booking_ref: str,
    principal: Principal,
    run_id: str,
    session_id: str,
    tools: Mapping[str, ToolSpec],
    booking: BookingSnapshot | None = None,
    prior_calls: int = 0,
    cap_already_reported: bool = False,
    max_calls: int | None = None,
    timeout_s: float | None = None,
) -> InvestigatorRunResult:
    """Execute one specialist's batch of read-only steps under narrow toolset, call, and time caps."""
    effective_max_calls = spec.max_calls if max_calls is None else max_calls
    effective_timeout = spec.timeout_s if timeout_s is None else timeout_s
    result = InvestigatorRunResult(
        investigator=spec.name,
        issue_id=issue_id,
        calls_used=prior_calls,
        cap_reached=cap_already_reported,
    )

    async def _run_batch() -> None:
        for step in steps:
            tool_spec = tools.get(step.tool)

            # Enforce narrow read-only specialist toolset before touching the registry.
            if step.tool not in spec.allowed_tools:
                detail = (
                    f"Investigator '{spec.name}' refused {step.tool}: outside its read-only toolset "
                    f"({', '.join(sorted(spec.allowed_tools))})."
                )
                guard_step = AgentStep(
                    id=deterministic_id("stp", run_id, "investigate", "refuse", spec.name, step.id),
                    run_id=run_id,
                    stage="investigate",
                    kind="guardrail",
                    name=f"investigator.{spec.name}.toolset",
                    summary=detail[:200],
                    status="error",
                    latency_ms=0,
                    at=now(),
                )
                result.outcomes.append(
                    StepOutcome(
                        step=step,
                        status="failed",
                        reason=detail,
                        error_code="policy_violation",
                        agent_step=guard_step,
                    )
                )
                continue

            if tool_spec is not None and tool_spec.side_effect not in ("read", "compute"):
                detail = (
                    f"Investigator '{spec.name}' refused {step.tool}: side_effect "
                    f"'{tool_spec.side_effect}' is not read-only."
                )
                guard_step = AgentStep(
                    id=deterministic_id("stp", run_id, "investigate", "readonly", spec.name, step.id),
                    run_id=run_id,
                    stage="investigate",
                    kind="guardrail",
                    name=f"investigator.{spec.name}.readonly",
                    summary=detail[:200],
                    status="error",
                    latency_ms=0,
                    at=now(),
                )
                result.outcomes.append(
                    StepOutcome(
                        step=step,
                        status="failed",
                        reason=detail,
                        error_code="policy_violation",
                        agent_step=guard_step,
                    )
                )
                continue

            if result.calls_used >= effective_max_calls:
                reason = f"Investigator '{spec.name}' reached its {effective_max_calls}-tool-call cap."
                if not result.cap_reached:
                    result.cap_reached = True
                    result.guardrail_steps.append(
                        AgentStep(
                            id=deterministic_id("stp", run_id, "investigate", "cap", spec.name, issue_id),
                            run_id=run_id,
                            stage="investigate",
                            kind="guardrail",
                            name=f"investigator.{spec.name}.cap",
                            summary=reason,
                            status="skipped",
                            latency_ms=0,
                            at=now(),
                        )
                    )
                result.outcomes.append(StepOutcome(step=step, status="skipped", reason=reason))
                continue

            result.calls_used += 1
            call_principal = adapters.supply_principal(principal) if step.tool.startswith("supply.") else principal
            call = await registry.execute(
                step.tool,
                step.args,
                principal=call_principal,
                stage="investigate",
                run_id=run_id,
                step_id=deterministic_id("stp", run_id, "investigate", step.id),
                session_id=session_id,
                tools=tools,
            )

            if call.result.ok and call.result.data is not None:
                finding = build_finding_from_step(
                    run_id=run_id,
                    step=step,
                    booking_ref=booking_ref,
                    data=call.result.data,
                    sources=call.result.sources,
                    as_of=call.result.as_of,
                    booking=booking,
                )
                result.outcomes.append(
                    StepOutcome(
                        step=step,
                        status="done",
                        data=call.result.data,
                        sources=call.result.sources,
                        as_of=call.result.as_of,
                        finding=finding,
                        agent_step=call.step,
                    )
                )
            else:
                err_code = call.result.error.code if call.result.error else "error"
                detail = call.result.error.detail if call.result.error else f"Tool {step.tool} failed."
                result.outcomes.append(
                    StepOutcome(
                        step=step,
                        status="failed",
                        reason=detail,
                        error_code=err_code,
                        agent_step=call.step,
                    )
                )

    try:
        async with asyncio.timeout(effective_timeout):
            await _run_batch()
    except TimeoutError:
        result.timed_out = True
        completed_ids = {outcome.step.id for outcome in result.outcomes}
        timeout_reason = f"Investigator '{spec.name}' exceeded the {effective_timeout:g}s time budget."
        result.guardrail_steps.append(
            AgentStep(
                id=deterministic_id("stp", run_id, "investigate", "timeout", spec.name, issue_id),
                run_id=run_id,
                stage="investigate",
                kind="guardrail",
                name=f"investigator.{spec.name}.timeout",
                summary=timeout_reason,
                status="error",
                latency_ms=round(effective_timeout * 1000),
                at=now(),
            )
        )
        for step in steps:
            if step.id not in completed_ids:
                result.outcomes.append(
                    StepOutcome(
                        step=step,
                        status="failed",
                        reason=timeout_reason,
                        error_code="timeout",
                    )
                )

    return result


class ConflictRecord(BaseModel):
    """Structured record of a conflict between two findings on the same issue."""

    issue_id: str
    fact_key: str
    winning_finding_id: str
    winning_source_kind: SourceKind
    winning_authority_rank: int
    winning_value: str
    conflicting_finding_id: str
    conflicting_source_kind: SourceKind
    conflicting_authority_rank: int
    conflicting_value: str
    summary: str


def _extract_comparable_facts(finding: Finding) -> list[tuple[str, str]]:
    """Extract normalized (fact_key, value) pairs that can be compared across findings on the same issue."""
    facts: list[tuple[str, str]] = []
    data = finding.data or {}

    if isinstance(data.get("fact_key"), str) and data.get("fact_value") is not None:
        facts.append((data["fact_key"].strip().lower(), str(data["fact_value"]).strip().lower()))

    booking_ref = data.get("booking_ref")
    if isinstance(booking_ref, str) and booking_ref:
        status = data.get("status")
        if isinstance(status, str) and status and ("hotel" in data or "supplier_id" in data):
            facts.append((f"booking_status:{booking_ref.upper()}", status.strip().lower()))

        charge = data.get("charge")
        if isinstance(charge, dict) and charge.get("amount_minor") is not None:
            facts.append((f"cancellation_charge:{booking_ref.upper()}", str(int(charge["amount_minor"]))))

    carrier = data.get("carrier")
    number = data.get("number")
    flight_status = data.get("status")
    if isinstance(carrier, str) and isinstance(number, str) and isinstance(flight_status, str):
        facts.append((f"flight_status:{carrier.strip().upper()}{number.strip()}", flight_status.strip().lower()))

    refunds = data.get("refunds")
    if isinstance(refunds, list) and refunds:
        for item in refunds:
            if isinstance(item, dict) and item.get("status"):
                ref_id = str(item.get("ref") or booking_ref or "primary").upper()
                facts.append((f"refund_status:{ref_id}", str(item["status"]).strip().lower()))
    elif isinstance(data.get("refund_ref"), str) and isinstance(data.get("refund_status"), str):
        facts.append((f"refund_status:{data['refund_ref'].upper()}", data["refund_status"].strip().lower()))

    return facts


def detect_and_link_conflicts(findings: list[Finding]) -> list[ConflictRecord]:
    """Detect conflicts between findings on the same issue, link `conflicts_with`, and pick lower-rank winner."""
    by_issue: dict[str, list[Finding]] = {}
    for finding in findings:
        by_issue.setdefault(finding.issue_id, []).append(finding)

    records: list[ConflictRecord] = []
    seen_pairs: set[tuple[str, str, str]] = set()

    for issue_id, group in by_issue.items():
        fact_entries: dict[str, list[tuple[Finding, str]]] = {}
        for finding in group:
            for key, val in _extract_comparable_facts(finding):
                fact_entries.setdefault(key, []).append((finding, val))

        for fact_key, entries in sorted(fact_entries.items()):
            distinct_vals = {val for _, val in entries}
            if len(distinct_vals) <= 1:
                continue

            for idx, (left, left_val) in enumerate(entries):
                for right, right_val in entries[idx + 1 :]:
                    if left.id == right.id or left_val == right_val:
                        continue
                    pair_key = (fact_key, min(left.id, right.id), max(left.id, right.id))
                    if pair_key in seen_pairs:
                        continue
                    seen_pairs.add(pair_key)

                    # Symmetrically link conflicts_with on both findings.
                    left_links = sorted({*(left.conflicts_with or []), right.id})
                    right_links = sorted({*(right.conflicts_with or []), left.id})
                    left.conflicts_with = left_links
                    right.conflicts_with = right_links

                    # Lower authority_rank wins (Contract §11.3); tie-break on confidence then id.
                    left_score = (left.authority_rank, -left.confidence, left.id)
                    right_score = (right.authority_rank, -right.confidence, right.id)
                    if left_score <= right_score:
                        winner, winner_val = left, left_val
                        loser, loser_val = right, right_val
                    else:
                        winner, winner_val = right, right_val
                        loser, loser_val = left, left_val

                    summary = (
                        f"Conflict on {fact_key}: {winner.source.kind} (rank {winner.authority_rank}) "
                        f"reports '{winner_val}' vs {loser.source.kind} (rank {loser.authority_rank}) "
                        f"reports '{loser_val}'; authoritative winner is {winner.source.kind}."
                    )
                    records.append(
                        ConflictRecord(
                            issue_id=issue_id,
                            fact_key=fact_key,
                            winning_finding_id=winner.id,
                            winning_source_kind=winner.source.kind,
                            winning_authority_rank=winner.authority_rank,
                            winning_value=winner_val,
                            conflicting_finding_id=loser.id,
                            conflicting_source_kind=loser.source.kind,
                            conflicting_authority_rank=loser.authority_rank,
                            conflicting_value=loser_val,
                            summary=summary,
                        )
                    )

    return records
