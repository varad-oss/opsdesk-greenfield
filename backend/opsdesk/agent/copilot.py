"""Staff copilot for tickets (M1-20): summarize, next_best_action, draft_reply, investigate.

Runs strictly read-only tool calls through `registry.execute` as the signed-in staff principal,
persists a real `AgentRun` (`trigger="copilot"`), `AgentStep`s, `Finding`s, and `ResolutionOption`s
(plus a `HandoffBrief` on `investigate`), and never mutates bookings, money, or tickets.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from opsdesk.agent import adapters, nlu, persistence, registry, verifier
from opsdesk.agent.schemas import (
    AgentRun,
    AgentStep,
    Calculation,
    Finding,
    HandoffBrief,
    ResolutionOption,
    RunStarted,
)
from opsdesk.agent.standins import tools_for_runtime
from opsdesk.ai.public import (
    INTENTS,
    ChatMessage,
    MissingFixtureError,
    ModelRequest,
    RequestMetadata,
    get_gateway,
    redact,
)
from opsdesk.core.errors import ProblemError, not_found
from opsdesk.core.ids import new_id
from opsdesk.core.money import Money
from opsdesk.core.tenancy import Principal
from opsdesk.core.time import now
from opsdesk.core.tools import ToolSpec
from opsdesk.core.types import SourceRef

CopilotAction = Literal["summarize", "next_best_action", "draft_reply", "investigate"]

_CITY_TO_REGION: dict[str, str] = {
    "dubai": "middle_east",
    "abu dhabi": "middle_east",
    "doha": "middle_east",
    "riyadh": "middle_east",
    "phuket": "southeast_asia",
    "bangkok": "southeast_asia",
    "singapore": "southeast_asia",
    "bali": "southeast_asia",
    "mumbai": "india",
    "delhi": "india",
    "goa": "india",
    "bengaluru": "india",
    "jaipur": "india",
}


@dataclass
class _TicketContext:
    ticket_id: str
    agency_id: str
    ticket: dict[str, Any]
    sla: dict[str, Any] | None = None
    linked: list[dict[str, Any]] = field(default_factory=list)
    side_conversations: list[dict[str, Any]] = field(default_factory=list)
    booking: dict[str, Any] | None = None
    refunds: list[dict[str, Any]] = field(default_factory=list)
    policy: dict[str, Any] | None = None
    advisories: list[dict[str, Any]] = field(default_factory=list)
    flight_status: dict[str, Any] | None = None
    kb_hits: list[dict[str, Any]] = field(default_factory=list)
    existing_brief: HandoffBrief | None = None
    steps: list[AgentStep] = field(default_factory=list)
    sources: list[SourceRef] = field(default_factory=list)


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if hasattr(value, "model_dump"):
        return dict(value.model_dump(mode="json"))
    return {}


def _as_list(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if isinstance(value, list):
        return [_as_dict(v) for v in value]
    data = _as_dict(value)
    for key in ("items", "refunds", "advisories", "hits", "results", "conversations", "links", "tickets"):
        if isinstance(data.get(key), list):
            return [_as_dict(v) for v in data[key]]
    return []


def _format_money(raw: Any) -> str | None:
    if isinstance(raw, Money):
        return f"₹{raw.amount_minor / 100:,.2f}"
    if isinstance(raw, dict) and "amount_minor" in raw:
        return f"₹{int(raw['amount_minor']) / 100:,.2f}"
    return None


def _dedupe_sources(sources: list[SourceRef]) -> list[SourceRef]:
    seen: set[tuple[str, str]] = set()
    out: list[SourceRef] = []
    for src in sources:
        key = (src.kind, src.ref)
        if key not in seen:
            seen.add(key)
            out.append(src)
    return out


def _policy_charge_and_tier(policy: dict[str, Any] | None) -> tuple[Money | None, str]:
    if not policy:
        return None, "current tier"
    current_tier = policy.get("current_tier")
    if isinstance(current_tier, dict):
        raw_charge = current_tier.get("charge")
        charge = (
            Money.model_validate(raw_charge) if isinstance(raw_charge, dict) and "amount_minor" in raw_charge else None
        )
        tier_label = str(current_tier.get("label") or "current tier")
        return charge, tier_label
    raw_charge = policy.get("current_charge") or policy.get("charge")
    charge = Money.model_validate(raw_charge) if isinstance(raw_charge, dict) and "amount_minor" in raw_charge else None
    tier_label = str(policy.get("tier_label") or policy.get("policy_tier_label") or "current tier")
    return charge, tier_label


async def _call_tool(
    name: str,
    args: dict[str, Any],
    *,
    principal: Principal,
    stage: Literal["resolve_context", "investigate"],
    run_id: str,
    ticket_id: str,
    tools: Mapping[str, ToolSpec],
) -> tuple[Any, AgentStep]:
    call = await registry.execute(
        name,
        args,
        principal=principal,
        stage=stage,
        run_id=run_id,
        ticket_id=ticket_id,
        tools=tools,
    )
    return (call.result.data if call.result.ok else None), call.step


async def _gather_context(
    principal: Principal,
    ticket_id: str,
    ask: CopilotAction,
    run_id: str,
) -> _TicketContext:
    tools = tools_for_runtime()
    ticket_call = await registry.execute(
        "cases.get_ticket",
        {"ticket_id": ticket_id},
        principal=principal,
        stage="resolve_context",
        run_id=run_id,
        ticket_id=ticket_id,
        tools=tools,
    )
    if not ticket_call.result.ok or ticket_call.result.data is None:
        err = ticket_call.result.error
        if err is not None and err.code == "not_found":
            raise not_found("ticket")
        raise ProblemError(err.code if err else "upstream_unavailable", detail=ticket_call.result.summary)

    ticket = _as_dict(ticket_call.result.data)
    ticket_body = _as_dict(ticket.get("ticket")) if isinstance(ticket.get("ticket"), dict) else ticket
    agency_id = str(ticket_body.get("agency_id") or "")
    booking_ref = str(ticket_body.get("booking_ref") or "").strip() or None
    intent_code = str(ticket_body.get("intent_code") or "").strip() or None
    title = str(ticket_body.get("title") or "")
    description = str(ticket_body.get("description") or "")

    ctx = _TicketContext(
        ticket_id=ticket_id,
        agency_id=agency_id,
        ticket=ticket,
        steps=[ticket_call.step],
        sources=list(ticket_call.step.sources),
    )

    # Wave 1: ticket-scoped and booking-scoped read-only checks in parallel.
    wave1: list[tuple[str, Any]] = []
    if "sla.get_ticket_sla" in tools:
        wave1.append(
            (
                "sla",
                _call_tool(
                    "sla.get_ticket_sla",
                    {"ticket_id": ticket_id},
                    principal=principal,
                    stage="resolve_context",
                    run_id=run_id,
                    ticket_id=ticket_id,
                    tools=tools,
                ),
            )
        )
    if "cases.get_linked_tickets" in tools:
        wave1.append(
            (
                "linked",
                _call_tool(
                    "cases.get_linked_tickets",
                    {"ticket_id": ticket_id},
                    principal=principal,
                    stage="resolve_context",
                    run_id=run_id,
                    ticket_id=ticket_id,
                    tools=tools,
                ),
            )
        )
    if "supply.list_side_conversations" in tools:
        side_args: dict[str, Any] = {"ticket_id": ticket_id}
        if booking_ref:
            side_args["booking_ref"] = booking_ref
        wave1.append(
            (
                "side_conversations",
                _call_tool(
                    "supply.list_side_conversations",
                    side_args,
                    principal=principal,
                    stage="resolve_context",
                    run_id=run_id,
                    ticket_id=ticket_id,
                    tools=tools,
                ),
            )
        )
    if booking_ref and "travel.get_booking" in tools:
        wave1.append(
            (
                "booking",
                _call_tool(
                    "travel.get_booking",
                    {"booking_ref": booking_ref},
                    principal=principal,
                    stage="investigate",
                    run_id=run_id,
                    ticket_id=ticket_id,
                    tools=tools,
                ),
            )
        )
    if booking_ref and "travel.get_refunds" in tools:
        wave1.append(
            (
                "refunds",
                _call_tool(
                    "travel.get_refunds",
                    {"booking_ref": booking_ref},
                    principal=principal,
                    stage="investigate",
                    run_id=run_id,
                    ticket_id=ticket_id,
                    tools=tools,
                ),
            )
        )

    existing_brief, *wave1_results = await asyncio.gather(
        persistence.get_brief_for_ticket(principal, ticket_id),
        *(coro for _, coro in wave1),
    )
    ctx.existing_brief = existing_brief
    booking_snap = None
    for (key, _), (data, step) in zip(wave1, wave1_results, strict=True):
        ctx.steps.append(step)
        ctx.sources.extend(step.sources)
        if key == "sla" and data is not None:
            ctx.sla = _as_dict(data)
        elif key == "linked" and data is not None:
            ctx.linked = _as_list(data)
        elif key == "side_conversations" and data is not None:
            adapted_convs = adapters.to_side_conversations_list(data)
            ctx.side_conversations = adapted_convs if adapted_convs is not None else _as_list(data)
        elif key == "booking" and data is not None:
            booking_snap = adapters.to_booking_snapshot(data)
            ctx.booking = booking_snap.model_dump(mode="json") if booking_snap is not None else _as_dict(data)
        elif key == "refunds" and data is not None:
            adapted_refunds = adapters.to_refunds_list(data)
            ctx.refunds = adapted_refunds if adapted_refunds is not None else _as_list(data)

    # Wave 2: deeper domain checks (policy, KB, advisories, flight status).
    wave2: list[tuple[str, Any]] = []
    if booking_ref and ctx.booking and "travel.get_cancellation_policy" in tools:
        wave2.append(
            (
                "policy",
                _call_tool(
                    "travel.get_cancellation_policy",
                    {"booking_ref": booking_ref},
                    principal=principal,
                    stage="investigate",
                    run_id=run_id,
                    ticket_id=ticket_id,
                    tools=tools,
                ),
            )
        )
    if ask in ("investigate", "next_best_action"):
        if "knowledge.search" in tools:
            query = " ".join(p for p in [intent_code or "", title] if p).strip() or "cancellation policy"
            wave2.append(
                (
                    "kb",
                    _call_tool(
                        "knowledge.search",
                        {"query": query},
                        principal=principal,
                        stage="investigate",
                        run_id=run_id,
                        ticket_id=ticket_id,
                        tools=tools,
                    ),
                )
            )
        if "travel.get_advisories" in tools:
            region = _resolve_region(ticket_body, ctx.booking)
            if region:
                wave2.append(
                    (
                        "advisories",
                        _call_tool(
                            "travel.get_advisories",
                            {"region": region},
                            principal=principal,
                            stage="investigate",
                            run_id=run_id,
                            ticket_id=ticket_id,
                            tools=tools,
                        ),
                    )
                )
        search_text = f"{title} {description} {(ctx.booking or {}).get('note') or ''}"
        flights = nlu.extract_flights(search_text)
        if flights and "travel.get_flight_status" in tools:
            parts = flights[0].replace("-", " ").split()
            carrier = parts[0][:2] if parts else ""
            flt_num = parts[1] if len(parts) > 1 else parts[0][2:]
            if carrier and flt_num:
                wave2.append(
                    (
                        "flight",
                        _call_tool(
                            "travel.get_flight_status",
                            {
                                "carrier": carrier,
                                "number": flt_num,
                                "date": _flight_date(ctx.booking),
                            },
                            principal=principal,
                            stage="investigate",
                            run_id=run_id,
                            ticket_id=ticket_id,
                            tools=tools,
                        ),
                    )
                )

    if wave2:
        wave2_results = await asyncio.gather(*(coro for _, coro in wave2))
        for (key, _), (data, step) in zip(wave2, wave2_results, strict=True):
            ctx.steps.append(step)
            ctx.sources.extend(step.sources)
            if key == "policy" and data is not None:
                adapted_policy = adapters.to_policy_output(data, booking_ref=booking_ref, booking=booking_snap)
                ctx.policy = adapted_policy.model_dump(mode="json") if adapted_policy is not None else _as_dict(data)
            elif key == "kb" and data is not None:
                adapted_kb = adapters.to_kb_hits_list(data)
                ctx.kb_hits = adapted_kb if adapted_kb is not None else _as_list(data)
            elif key == "advisories" and data is not None:
                adapted_adv = adapters.to_advisories_list(data)
                ctx.advisories = adapted_adv if adapted_adv is not None else _as_list(data)
            elif key == "flight" and data is not None:
                adapted_flt = adapters.to_flight_dict(data)
                ctx.flight_status = adapted_flt if adapted_flt is not None else _as_dict(data)

    ctx.sources = _dedupe_sources(ctx.sources)
    return ctx


def _resolve_region(ticket_body: dict[str, Any], booking: dict[str, Any] | None) -> str | None:
    ticket_region = ticket_body.get("region")
    if isinstance(ticket_region, str) and ticket_region.strip():
        return ticket_region.strip()
    if booking:
        for key in ("city", "destination", "destination_city"):
            val = booking.get(key)
            if isinstance(val, str) and val.strip():
                mapped = _CITY_TO_REGION.get(val.strip().lower())
                if mapped:
                    return mapped
    return None


def _flight_date(booking: dict[str, Any] | None) -> str:
    if booking:
        check_in = booking.get("check_in")
        if isinstance(check_in, str) and len(check_in) >= 10:
            return check_in[:10]
    return now().date().isoformat()


def _ticket_body(ctx: _TicketContext) -> dict[str, Any]:
    raw = ctx.ticket.get("ticket")
    return _as_dict(raw) if isinstance(raw, dict) else ctx.ticket


def _ticket_number(ctx: _TicketContext) -> str:
    tb = _ticket_body(ctx)
    return str(tb.get("ticket_number") or tb.get("number") or ctx.ticket_id)


def _build_domain_findings(ctx: _TicketContext, issue_id: str) -> list[Finding]:
    tb = _ticket_body(ctx)
    number = _ticket_number(ctx)
    title = str(tb.get("title") or "Untitled ticket")
    status = str(tb.get("status") or "unknown")
    priority = str(tb.get("priority") or "normal")
    intent_code = str(tb.get("intent_code") or "other")
    intent_label = INTENTS.get(intent_code, (intent_code, (), ()))[0]
    booking_ref = tb.get("booking_ref")

    at = now()
    findings: list[Finding] = [
        Finding(
            id=new_id("fnd"),
            issue_id=issue_id,
            claim=f"Ticket {number} ({status}, {priority} priority, {intent_label}): {title}",
            data={
                "ticket_id": ctx.ticket_id,
                "ticket_number": number,
                "status": status,
                "priority": priority,
                "intent_code": intent_code,
                "booking_ref": booking_ref,
            },
            source=SourceRef(kind="case_history", ref=ctx.ticket_id, label=f"Ticket {number}", as_of=at),
            authority_rank=4,
            confidence=1.0,
        )
    ]

    if ctx.sla:
        sla_status = str(ctx.sla.get("state") or ctx.sla.get("status") or "ok")
        due_at = ctx.sla.get("resolution_due_at")
        findings.append(
            Finding(
                id=new_id("fnd"),
                issue_id=issue_id,
                claim=f"SLA status is {sla_status}" + (f" (resolution due {due_at})" if due_at else ""),
                data=ctx.sla,
                source=SourceRef(kind="case_history", ref=ctx.ticket_id, label=f"SLA · {sla_status}", as_of=at),
                authority_rank=3,
                confidence=1.0,
            )
        )

    if ctx.linked:
        linked_ids = [str(x.get("id") or x.get("ticket_id") or "") for x in ctx.linked[:5]]
        findings.append(
            Finding(
                id=new_id("fnd"),
                issue_id=issue_id,
                claim=f"{len(ctx.linked)} linked ticket(s) found on the same booking/agency/case group.",
                data={"count": len(ctx.linked), "linked_ids": linked_ids},
                source=SourceRef(
                    kind="case_history",
                    ref=ctx.ticket_id,
                    label=f"Linked tickets ({len(ctx.linked)})",
                    as_of=at,
                ),
                authority_rank=4,
                confidence=1.0,
            )
        )

    if ctx.booking and booking_ref:
        b_status = str(ctx.booking.get("status") or "confirmed")
        hotel = str(ctx.booking.get("hotel") or "").strip()
        paid = _format_money(ctx.booking.get("paid") or ctx.booking.get("total"))
        hotel_part = f" at {hotel}" if hotel else ""
        paid_part = f" (paid {paid})" if paid else ""
        findings.append(
            Finding(
                id=new_id("fnd"),
                issue_id=issue_id,
                claim=f"Booking {booking_ref}{hotel_part} is {b_status}{paid_part}",
                data={
                    "booking_ref": booking_ref,
                    "hotel": hotel or None,
                    "status": b_status,
                    "paid": ctx.booking.get("paid") or ctx.booking.get("total"),
                },
                source=SourceRef(kind="booking_system", ref=str(booking_ref), label=f"Booking {booking_ref}", as_of=at),
                authority_rank=1,
                confidence=1.0,
            )
        )

    if ctx.policy and booking_ref:
        charge_money, tier = _policy_charge_and_tier(ctx.policy)
        charge = _format_money(charge_money)
        findings.append(
            Finding(
                id=new_id("fnd"),
                issue_id=issue_id,
                claim=f"Cancellation policy ({tier})" + (f": charge {charge}" if charge else ""),
                data=ctx.policy,
                source=SourceRef(kind="policy_kb", ref=str(booking_ref), label=f"Policy · {booking_ref}", as_of=at),
                authority_rank=1,
                confidence=1.0,
            )
        )

    for refund in ctx.refunds[:3]:
        ref_id = str(refund.get("ref") or refund.get("id") or "refund")
        r_status = str(refund.get("status") or "processing")
        amt = _format_money(refund.get("amount"))
        age_days = refund.get("age_days")
        age_part = f", {age_days} day(s) pending" if isinstance(age_days, int) else ""
        findings.append(
            Finding(
                id=new_id("fnd"),
                issue_id=issue_id,
                claim=f"Refund {ref_id} is {r_status}" + (f" for {amt}" if amt else "") + age_part,
                data=refund,
                source=SourceRef(kind="booking_system", ref=ref_id, label=f"Refund {ref_id}", as_of=at),
                authority_rank=2,
                confidence=1.0,
            )
        )

    if ctx.side_conversations:
        findings.append(
            Finding(
                id=new_id("fnd"),
                issue_id=issue_id,
                claim=f"{len(ctx.side_conversations)} supplier side conversation(s) attached to this ticket.",
                data={"count": len(ctx.side_conversations)},
                source=SourceRef(kind="supplier_system", ref=ctx.ticket_id, label="Side conversations", as_of=at),
                authority_rank=4,
                confidence=1.0,
            )
        )

    if ctx.flight_status:
        carrier = ctx.flight_status.get("carrier") or ""
        flt_no = ctx.flight_status.get("number") or ""
        flt_code = f"{carrier} {flt_no}".strip() or "Flight"
        flt_state = str(ctx.flight_status.get("status") or "unknown")
        reason = ctx.flight_status.get("reason")
        findings.append(
            Finding(
                id=new_id("fnd"),
                issue_id=issue_id,
                claim=f"Flight {flt_code} status is {flt_state}" + (f" ({reason})" if reason else ""),
                data=ctx.flight_status,
                source=SourceRef(kind="flight_status", ref=flt_code, label=f"Flight {flt_code}", as_of=at),
                authority_rank=5,
                confidence=1.0,
            )
        )

    if ctx.advisories:
        first_adv = ctx.advisories[0]
        adv_title = first_adv.get("title") or first_adv.get("summary") or "disruption advisory"
        findings.append(
            Finding(
                id=new_id("fnd"),
                issue_id=issue_id,
                claim=f"Active travel advisory: {adv_title}",
                data=first_adv,
                source=SourceRef(
                    kind="official_advisory",
                    ref=str(first_adv.get("id") or "advisory"),
                    label="Travel advisory",
                    as_of=at,
                ),
                authority_rank=5,
                confidence=0.95,
            )
        )

    return findings


def _build_summary_text(ctx: _TicketContext, findings: list[Finding]) -> tuple[str, list[str]]:
    tb = _ticket_body(ctx)
    number = _ticket_number(ctx)
    title = str(tb.get("title") or "Untitled ticket")
    status = str(tb.get("status") or "open")
    priority = str(tb.get("priority") or "normal")
    intent_code = str(tb.get("intent_code") or "other")
    intent_label = INTENTS.get(intent_code, (intent_code, (), ()))[0]
    booking_ref = tb.get("booking_ref")

    bullets = [f.claim for f in findings]
    if ctx.existing_brief:
        bullets.append(f"Existing agent brief: {ctx.existing_brief.current_state}")

    head = f"{number} ({status}, {priority} priority, {intent_label}): {title}."
    if booking_ref:
        head += f" Booking: {booking_ref}."
    if ctx.sla:
        sla_status = ctx.sla.get("state") or ctx.sla.get("status")
        if sla_status:
            head += f" SLA: {sla_status}."
    if ctx.linked:
        head += f" {len(ctx.linked)} linked ticket(s)."
    if ctx.refunds:
        r0 = ctx.refunds[0]
        amt = _format_money(r0.get("amount"))
        head += f" Refund {r0.get('ref') or r0.get('id')} is {r0.get('status') or 'in progress'}" + (
            f" ({amt})." if amt else "."
        )
    elif ctx.booking:
        head += f" Booking status: {ctx.booking.get('status') or 'confirmed'}."
    return head, bullets


def _build_next_best_actions(ctx: _TicketContext, issue_id: str) -> tuple[str, list[str], list[ResolutionOption]]:
    tb = _ticket_body(ctx)
    intent_code = str(tb.get("intent_code") or "other")
    status = str(tb.get("status") or "open")
    booking_ref = str(tb.get("booking_ref") or "").strip() or None
    sla_status = str((ctx.sla or {}).get("state") or (ctx.sla or {}).get("status") or "").lower()

    actions: list[str] = []
    options: list[ResolutionOption] = []

    if sla_status in ("at_risk", "breached") or status == "escalated":
        actions.append(
            f"Prioritise immediately: SLA is {sla_status or status}; "
            "verify owner and escalate to Escalation Manager if unresolved."
        )

    if intent_code in ("refund_status", "refund_dispute") or ctx.refunds:
        if ctx.refunds:
            r0 = ctx.refunds[0]
            ref = str(r0.get("ref") or r0.get("id") or "refund")
            r_status = str(r0.get("status") or "processing")
            amt = _format_money(r0.get("amount"))
            age_days = r0.get("age_days")
            age_note = f", {age_days} days pending" if isinstance(age_days, int) else ""
            actions.append(
                f"Share verified refund status for {ref} ({r_status}"
                + (f", {amt}" if amt else "")
                + f"{age_note}) and chase finance/supplier if past SLA."
            )
            options.append(
                ResolutionOption(
                    id=new_id("rop"),
                    issue_id=issue_id,
                    kind="refund_chase",
                    title=f"Chase refund {ref} ({r_status})",
                    explanation=f"Confirm settlement ETA for {ref} and update the agency with a scheduled follow-up.",
                    is_requested_action=True,
                    is_retention_offer=False,
                    recommended=True,
                    rank=1,
                )
            )
        else:
            actions.append("Check refund ledger for booking and confirm whether a refund entry has been initiated.")
            options.append(
                ResolutionOption(
                    id=new_id("rop"),
                    issue_id=issue_id,
                    kind="refund_chase",
                    title="Verify refund ledger entry",
                    explanation="No refund record returned yet; check finance settlement queue before replying.",
                    is_requested_action=True,
                    is_retention_offer=False,
                    recommended=True,
                    rank=1,
                )
            )
    elif intent_code in ("cancellation", "cancellation_waiver", "disruption_flight", "disruption_advisory"):
        charge, _ = _policy_charge_and_tier(ctx.policy)
        charge_text = _format_money(charge) or "quoted policy charge"
        actions.append(f"Confirm exact cancellation quote ({charge_text}) with the agency before executing.")
        options.append(
            ResolutionOption(
                id=new_id("rop"),
                issue_id=issue_id,
                kind="cancel",
                title=f"Quote and confirm cancellation ({charge_text})",
                explanation="Always present the requested cancellation with its exact policy charge first.",
                charge=charge,
                is_requested_action=True,
                is_retention_offer=False,
                recommended=not bool(ctx.advisories or ctx.flight_status),
                rank=1,
            )
        )
        if ctx.advisories or ctx.flight_status or intent_code == "cancellation_waiver":
            actions.append("Request a supplier charge waiver citing the verified disruption/waiver evidence.")
            options.append(
                ResolutionOption(
                    id=new_id("rop"),
                    issue_id=issue_id,
                    kind="waiver_then_cancel",
                    title="Request supplier waiver before cancelling",
                    explanation=(
                        "Disruption/waiver signal detected; open a supplier waiver request "
                        "and hold cancellation until decided."
                    ),
                    charge=Money.zero(),
                    is_requested_action=False,
                    is_retention_offer=False,
                    recommended=True,
                    rank=2,
                )
            )
    elif intent_code == "reconfirmation":
        actions.append("Verify hotel confirmation number (HCN) with supplier and send directly to the agency.")
        options.append(
            ResolutionOption(
                id=new_id("rop"),
                issue_id=issue_id,
                kind="reconfirm",
                title="Reconfirm booking and share HCN",
                explanation="Confirm active reservation with the property and post the HCN to the ticket.",
                is_requested_action=True,
                is_retention_offer=False,
                recommended=True,
                rank=1,
            )
        )
    elif intent_code == "amendment_dates":
        actions.append("Check date-change availability and rate difference before quoting the agency.")
        options.append(
            ResolutionOption(
                id=new_id("rop"),
                issue_id=issue_id,
                kind="amend_dates",
                title="Quote date amendment",
                explanation="Verify new dates and rate parity with the supplier, then obtain agency consent.",
                is_requested_action=True,
                is_retention_offer=False,
                recommended=True,
                rank=1,
            )
        )
    elif intent_code == "special_assistance":
        actions.append("Confirm accessibility/assistance requirements with the property via side conversation.")
        options.append(
            ResolutionOption(
                id=new_id("rop"),
                issue_id=issue_id,
                kind="special_assistance",
                title="Confirm special assistance with hotel",
                explanation="Message the property with the traveller's accessibility needs and record confirmation.",
                is_requested_action=True,
                is_retention_offer=False,
                recommended=True,
                rank=1,
            )
        )
    else:
        actions.append(
            "Review ticket timeline"
            + (f" and booking {booking_ref}" if booking_ref else "")
            + ", then send a clear status update to the agency."
        )
        options.append(
            ResolutionOption(
                id=new_id("rop"),
                issue_id=issue_id,
                kind="escalate" if sla_status in ("at_risk", "breached") else "no_action",
                title="Update agency after verifying case details",
                explanation="Confirm next milestone with the requester and document in the ticket timeline.",
                is_requested_action=True,
                is_retention_offer=False,
                recommended=True,
                rank=1,
            )
        )

    if ctx.side_conversations:
        actions.append(
            f"Check {len(ctx.side_conversations)} active supplier side conversation(s) for pending supplier replies."
        )
    if ctx.existing_brief and ctx.existing_brief.recommended_next_steps:
        for step_text in ctx.existing_brief.recommended_next_steps[:2]:
            if step_text not in actions:
                actions.append(step_text)

    summary = "Next best actions: " + " ".join(f"{idx + 1}. {a}" for idx, a in enumerate(actions[:4]))
    return summary, actions, options


def _verify_draft_against_evidence(
    ctx: _TicketContext, findings: list[Finding], fallback: str, candidate: str
) -> list[str]:
    """Return any money, percentage, date, or reference claims in `candidate` unsupported by verified context."""
    allowed_paise: set[int] = set()
    allowed_percents: set[str] = set()
    allowed_dates: set[str] = set()
    allowed_refs: set[str] = set()

    def _ingest_text(raw: str) -> None:
        for _, paise in verifier.extract_money(raw):
            allowed_paise.add(paise)
        for _, pct in verifier.extract_percentages(raw):
            allowed_percents.add(pct)
        for _, iso in verifier.extract_dates(raw):
            allowed_dates.add(iso)
        for ref in verifier.extract_refs(raw):
            allowed_refs.add(ref)

    def _ingest_obj(obj: Any) -> None:
        if isinstance(obj, dict):
            if "amount_minor" in obj and isinstance(obj["amount_minor"], int):
                allowed_paise.add(obj["amount_minor"])
            for v in obj.values():
                _ingest_obj(v)
        elif isinstance(obj, list):
            for item in obj:
                _ingest_obj(item)
        elif isinstance(obj, str):
            _ingest_text(obj)

    _ingest_text(fallback)
    _ingest_obj(ctx.ticket)
    _ingest_obj(ctx.booking)
    _ingest_obj(ctx.refunds)
    _ingest_obj(ctx.policy)
    for finding in findings:
        _ingest_text(finding.claim)
        _ingest_obj(finding.data)

    unsupported: list[str] = []
    for raw_tok, paise in verifier.extract_money(candidate):
        if paise not in allowed_paise and raw_tok not in unsupported:
            unsupported.append(raw_tok)
    for raw_tok, pct in verifier.extract_percentages(candidate):
        if pct not in allowed_percents and raw_tok not in unsupported:
            unsupported.append(raw_tok)
    for raw_tok, iso in verifier.extract_dates(candidate):
        if iso not in allowed_dates and raw_tok not in unsupported:
            unsupported.append(raw_tok)
    for ref in verifier.extract_refs(candidate):
        if ref not in allowed_refs and ref not in unsupported:
            unsupported.append(ref)
    return unsupported


async def _build_draft_reply(
    ctx: _TicketContext,
    findings: list[Finding],
    *,
    run_id: str,
) -> tuple[str, int, int, int, Money, list[AgentStep]]:
    """Build a grounded agency-facing reply draft (optional `converse.compose` LLM polish with claim verification)."""
    tb = _ticket_body(ctx)
    number = _ticket_number(ctx)
    title = str(tb.get("title") or "your request")
    booking_ref = str(tb.get("booking_ref") or "").strip() or None

    lines = [
        "Hi team,",
        "",
        f"Thank you for reaching out regarding {number}"
        + (f" (booking {booking_ref})" if booking_ref else "")
        + f" — {title}.",
    ]
    if ctx.refunds:
        r0 = ctx.refunds[0]
        ref = str(r0.get("ref") or r0.get("id") or "your refund")
        r_status = str(r0.get("status") or "processing")
        amt = _format_money(r0.get("amount"))
        age_days = r0.get("age_days")
        age_clause = f" ({age_days} days pending)" if isinstance(age_days, int) else ""
        lines.append(
            f"Our records show refund {ref} is currently {r_status}"
            + (f" for {amt}" if amt else "")
            + f"{age_clause}. We are monitoring it closely and will update you as soon as settlement is confirmed."
        )
    elif ctx.booking:
        b_status = str(ctx.booking.get("status") or "confirmed")
        hotel = str(ctx.booking.get("hotel") or "").strip()
        hotel_part = f" ({hotel})" if hotel else ""
        lines.append(f"We have checked booking {booking_ref}{hotel_part}, which is currently {b_status}.")
        if ctx.policy:
            charge_money, _ = _policy_charge_and_tier(ctx.policy)
            charge = _format_money(charge_money)
            if charge:
                lines.append(
                    f"Under the current cancellation policy, the applicable charge is {charge}. "
                    "Please let us know how you would like to proceed before we make any changes."
                )
    else:
        lines.append("We are reviewing the details on our side and will share a confirmed update shortly.")

    lines.extend(["", "Best regards,", "OpsDesk Support"])
    fallback = "\n".join(lines)

    # Optional model polish via frozen purpose `converse.compose` (redacted, claim-verified, graceful fallback).
    facts_block = "\n".join(f"- {redact(f.claim)}" for f in findings[:6])
    step_id = new_id("stp")
    req = ModelRequest(
        purpose="converse.compose",
        tier="fast",
        system=(
            "Draft a concise, polite B2B travel support reply to the agency based ONLY on the verified facts below. "
            "Do not invent any numbers, dates, references, or promises."
        ),
        messages=[
            ChatMessage(
                role="user",
                content=f"Ticket: {number}\nVerified facts:\n{facts_block}\n\nBase draft:\n{redact(fallback)}",
            )
        ],
        max_tokens=300,
        temperature=0.0,
        metadata=RequestMetadata(run_id=run_id, step_id=step_id, agency_id=ctx.agency_id, module="agent"),
    )
    try:
        resp = await get_gateway().complete(req)
        text = (resp.text or "").strip()
        if text:
            llm_step = AgentStep(
                id=step_id,
                run_id=run_id,
                stage="converse",
                kind="llm",
                name="converse.compose",
                summary=f"Polished draft reply ({resp.usage.input_tokens} in / {resp.usage.output_tokens} out tokens)",
                status="ok",
                latency_ms=resp.latency_ms,
                cost=resp.cost,
                sources=ctx.sources,
                at=now(),
            )
            unsupported = _verify_draft_against_evidence(ctx, findings, fallback, text)
            if unsupported:
                guardrail_step = AgentStep(
                    id=new_id("stp"),
                    run_id=run_id,
                    stage="verify",
                    kind="guardrail",
                    name="copilot.draft_reply_verifier",
                    summary=(
                        f"Rejected unverified claims in LLM draft ({', '.join(unsupported)}); used grounded draft."
                    ),
                    status="error",
                    latency_ms=1,
                    sources=ctx.sources,
                    at=now(),
                )
                return (
                    fallback,
                    resp.usage.input_tokens,
                    resp.usage.output_tokens,
                    1,
                    resp.cost,
                    [llm_step, guardrail_step],
                )
            return text, resp.usage.input_tokens, resp.usage.output_tokens, 1, resp.cost, [llm_step]
    except (MissingFixtureError, ProblemError):
        pass
    return fallback, 0, 0, 0, Money.zero(), []


def _build_investigation_brief(
    ctx: _TicketContext,
    findings: list[Finding],
    actions: list[str],
) -> HandoffBrief:
    tb = _ticket_body(ctx)
    intent_code = str(tb.get("intent_code") or "other")
    intent_label = INTENTS.get(intent_code, (intent_code, (), ()))[0]
    booking_ref = str(tb.get("booking_ref") or "").strip()
    bookings = [booking_ref] if booking_ref else []
    calculations: list[Calculation] = []
    if ctx.policy:
        charge_money, tier_label = _policy_charge_and_tier(ctx.policy)
        if charge_money is not None:
            calculations.append(
                Calculation(
                    label="Cancellation charge",
                    value=charge_money,
                    basis=tier_label,
                )
            )
    for refund in ctx.refunds[:2]:
        amt = refund.get("amount")
        if isinstance(amt, dict) and "amount_minor" in amt:
            calculations.append(
                Calculation(
                    label=f"Refund {refund.get('ref') or refund.get('id')}",
                    value=Money.model_validate(amt),
                    basis=f"Status: {refund.get('status') or 'processing'}",
                )
            )
    policies = [str(hit.get("title") or hit.get("code") or hit.get("id") or "KB policy") for hit in ctx.kb_hits[:3]]
    if ctx.policy and ctx.policy.get("policy_version"):
        policies.insert(0, f"Policy {ctx.policy['policy_version']}")

    return HandoffBrief(
        id=new_id("hof"),
        ticket_id=ctx.ticket_id,
        session_id=None,
        intent=intent_label,
        bookings=bookings,
        evidence=[f.source for f in findings],
        sources_checked=ctx.sources,
        policies=policies,
        calculations=calculations,
        actions_taken=[f"Copilot read-only investigation ran {len(ctx.steps)} tool check(s)."],
        current_state=f"Ticket status is {tb.get('status') or 'open'}; {len(findings)} verified finding(s) collected.",
        unresolved=[a for a in actions[:2]],
        recommended_next_steps=actions[:4] or ["Review findings and reply to agency."],
        confidence=0.88 if ctx.booking or ctx.refunds else 0.78,
        created_at=now(),
    )


async def run_copilot(principal: Principal, ticket_id: str, ask: CopilotAction) -> RunStarted:
    """Execute a read-only staff copilot action on `ticket_id` and persist the complete run trace."""
    started = now()
    run_id = new_id("run")
    issue_id = new_id("iss")

    ctx = await _gather_context(principal, ticket_id, ask, run_id)
    findings = _build_domain_findings(ctx, issue_id)
    options: list[ResolutionOption] = []
    tokens_in = 0
    tokens_out = 0
    model_calls = 0
    run_cost = Money.zero()
    extra_steps: list[AgentStep] = []

    if ask == "summarize":
        content, bullets = _build_summary_text(ctx, findings)
        output_data: dict[str, Any] = {"ask": ask, "title": "Case summary", "content": content, "bullets": bullets}
    elif ask == "next_best_action":
        content, actions, options = _build_next_best_actions(ctx, issue_id)
        output_data = {"ask": ask, "title": "Next best action", "content": content, "actions": actions}
    elif ask == "draft_reply":
        content, tokens_in, tokens_out, model_calls, run_cost, llm_steps = await _build_draft_reply(
            ctx, findings, run_id=run_id
        )
        extra_steps.extend(llm_steps)
        output_data = {"ask": ask, "title": "Draft reply", "content": content, "draft": content}
    else:  # investigate
        _, actions, options = _build_next_best_actions(ctx, issue_id)
        brief = _build_investigation_brief(ctx, findings, actions)
        await persistence.upsert_handoff_brief(principal, brief, agency_id=ctx.agency_id)
        summary_text, bullets = _build_summary_text(ctx, findings)
        content = f"Investigation complete ({len(findings)} findings, brief {brief.id}): {summary_text}"
        output_data = {
            "ask": ask,
            "title": "Investigation complete",
            "content": content,
            "bullets": bullets,
            "actions": actions,
            "brief_id": brief.id,
        }

    primary_finding = Finding(
        id=new_id("fnd"),
        issue_id=issue_id,
        claim=content,
        data=output_data,
        source=SourceRef(kind="case_history", ref=ticket_id, label=f"Copilot · {ask.replace('_', ' ')}", as_of=now()),
        authority_rank=6,
        confidence=0.9,
    )
    decision_step = AgentStep(
        id=new_id("stp"),
        run_id=run_id,
        stage="done",
        kind="decision",
        name=f"copilot.{ask}",
        summary=content,
        status="ok",
        latency_ms=max(1, int((now() - started).total_seconds() * 1000)),
        sources=ctx.sources,
        at=now(),
    )

    run = AgentRun(
        id=run_id,
        ticket_id=ticket_id,
        trigger="copilot",
        status="completed",
        stage="done",
        started_at=started,
        ended_at=now(),
        cost=run_cost,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        model_calls=model_calls,
    )
    await persistence.upsert_run(principal, run, agency_id=ctx.agency_id)
    for step in [*ctx.steps, *extra_steps, decision_step]:
        await persistence.upsert_step(principal, step, agency_id=ctx.agency_id)
    for finding in [primary_finding, *findings]:
        await persistence.upsert_finding(principal, finding, run_id, agency_id=ctx.agency_id)
    for option in options:
        await persistence.upsert_option(principal, option, run_id, agency_id=ctx.agency_id)

    return RunStarted(run_id=run_id)
