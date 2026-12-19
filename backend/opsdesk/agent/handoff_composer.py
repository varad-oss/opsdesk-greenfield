"""Handoff brief composer, trigger checks, claim verification, and escalate/route classification.

Builds every HandoffBrief section deterministically from the principal-scoped CaseFile, optionally
prepends a fact-free framing sentence from `handoff.summarize` (fast tier), and verifies all text
fields through `verifier.verify` before the brief is created.
"""

from __future__ import annotations

import json
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from opsdesk.agent import persistence, verifier
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.events import StepCompletedEvent
from opsdesk.agent.nodes import NodeHooks, deterministic_id, format_inr
from opsdesk.agent.playbooks import playbook_for_intent
from opsdesk.agent.schemas import AgentStep, Calculation, CaseIssue, LedgerOperation, Stage
from opsdesk.ai.public import (
    ChatMessage,
    MissingFixtureError,
    ModelRequest,
    RequestMetadata,
    get_gateway,
)
from opsdesk.core.errors import ProblemError
from opsdesk.core.money import Money
from opsdesk.core.time import now
from opsdesk.core.types import SourceRef

RUN_WALL_CLOCK_LIMIT_S: float = 120.0
LOW_CONFIDENCE_THRESHOLD: float = 0.6
DEFAULT_SUPPLIER_SILENCE_HOURS: float = 48.0
REPEATED_TOOL_FAILURE_LIMIT: int = 2

ESCALATION_TRIGGERS: frozenset[str] = frozenset(
    {
        "policy_outside_authority",
        "low_confidence",
        "repeated_tool_failure",
        "suspected_fraud",
    }
)

_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "handoff_summarize.md"
_AI_MENTION_RE = re.compile(r"\b(?:AI|artificial intelligence|language model|LLM|chatbot)\b", re.IGNORECASE)
_RAW_TOOL_PREFIX_RE = re.compile(r"^[a-z_]+\.[a-z_]+(?::\s*|\s+)")
_ESCALATE_REASON_RE = re.compile(
    r"\b(?:outside authority|policy outside|low confidence|failed repeatedly|failed twice|suspected fraud|fraud)\b",
    re.IGNORECASE,
)

_CITY_REGION: dict[str, Literal["india", "middle_east", "southeast_asia"]] = {
    "dubai": "middle_east",
    "abu dhabi": "middle_east",
    "doha": "middle_east",
    "riyadh": "middle_east",
    "muscat": "middle_east",
    "phuket": "southeast_asia",
    "singapore": "southeast_asia",
    "bangkok": "southeast_asia",
    "bali": "southeast_asia",
    "kuala lumpur": "southeast_asia",
    "mumbai": "india",
    "delhi": "india",
    "new delhi": "india",
    "goa": "india",
    "bengaluru": "india",
    "bangalore": "india",
    "chennai": "india",
    "hyderabad": "india",
    "jaipur": "india",
}

_INTENT_SKILL: dict[str, str] = {
    "refund_status": "refunds",
    "cancellation": "cancellations",
    "cancel_booking": "cancellations",
    "reconfirmation": "reconfirmations",
    "amendment_dates": "amendments",
    "special_assistance": "special_assistance",
}


class BriefDraft(BaseModel):
    """Structured content for `agent.create_handoff_brief` before ticket_id/session_id are attached."""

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
    confidence: float = Field(ge=0.0, le=1.0)


@lru_cache(maxsize=1)
def _load_summarize_prompt() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8").strip()


async def record_guardrail_step(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    step_id: str,
    stage: Stage,
    name: str,
    summary: str,
    status: Literal["ok", "error", "skipped"],
    kind: Literal["llm", "guardrail", "decision"] = "guardrail",
    cost: Money | None = None,
    latency_ms: int = 0,
) -> AgentStep:
    principal = state.principal.to_principal()
    step = AgentStep(
        id=step_id,
        run_id=state.run_id,
        stage=stage,
        kind=kind,
        name=name,
        summary=summary,
        status=status,
        cost=cost or Money.zero(),
        latency_ms=latency_ms,
        at=now(),
    )
    state.steps.append(step)
    state.step_counter += 1
    await persistence.upsert_step(principal, step)
    hooks.emit(state.session_id, StepCompletedEvent(data=step))
    return step


async def check_wall_clock(state: CaseFile, hooks: NodeHooks, *, stage: Stage) -> bool:
    """Return True and route to handoff if the run wall-clock limit has been exceeded."""
    elapsed_s = (now() - state.started_at).total_seconds()
    if elapsed_s <= RUN_WALL_CLOCK_LIMIT_S:
        return False
    reason = f"Run wall-clock limit ({RUN_WALL_CLOCK_LIMIT_S:g}s) exceeded; handing off to an operations specialist."
    state.handoff_trigger = "wall_clock_timeout"
    state.handoff_reason = reason
    state.route = "handoff"
    await record_guardrail_step(
        state,
        hooks,
        step_id=deterministic_id("stp", state.run_id, "handoff_trigger", "wall_clock", stage),
        stage=stage,
        name="handoff_trigger",
        summary=f"wall_clock_timeout: {reason}",
        status="error",
    )
    return True


async def trigger_budget_handoff(state: CaseFile, hooks: NodeHooks, *, stage: Stage, detail: str | None = None) -> None:
    """Record a budget-exceeded handoff trigger in state and trace."""
    state.budget.spent_minor = max(state.budget.spent_minor, state.budget.limit_minor + 1)
    reason = detail or "Run budget limit exceeded; handing off to an operations specialist."
    state.handoff_trigger = "budget_exceeded"
    state.handoff_reason = reason
    state.route = "handoff"
    await record_guardrail_step(
        state,
        hooks,
        step_id=deterministic_id("stp", state.run_id, "handoff_trigger", "budget", stage),
        stage=stage,
        name="handoff_trigger",
        summary=f"budget_exceeded: {reason}",
        status="error",
    )


def _dedup_sources(sources: list[SourceRef]) -> list[SourceRef]:
    seen: set[tuple[str, str]] = set()
    out: list[SourceRef] = []
    for src in sources:
        key = (src.kind, src.ref)
        if key not in seen:
            seen.add(key)
            out.append(src)
    return out


def _dedup_strings(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        cleaned = " ".join(item.split()).strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            out.append(cleaned)
    return out


def _clean_action_summary(step: AgentStep) -> str | None:
    """Turn a recorded AgentStep into a meaningful human-readable action summary (no raw tool names)."""
    if step.name in {"claim_verifier", "brief_claim_verifier", "converse.compose", "handoff.summarize"}:
        return None
    if step.name in {"agent.create_handoff_brief", "cases.escalate_ticket", "cases.route_ticket"}:
        return None
    summary = " ".join(step.summary.split()).strip()
    if not summary:
        return None
    # Strip raw dotted tool prefix (e.g. "travel.get_refunds: ...") if present.
    summary = _RAW_TOOL_PREFIX_RE.sub("", summary).strip()
    if not summary:
        return None
    return summary[0].upper() + summary[1:]


def _operation_for_issue(state: CaseFile, resolved_ref: str | None) -> LedgerOperation | None:
    if not resolved_ref:
        return None
    for op in reversed(state.operations):
        if op.booking_ref == resolved_ref:
            return op
    return None


def _compute_confidence(
    state: CaseFile,
    issue: CaseIssue | None,
    trigger_kind: str | None,
) -> float:
    if issue is not None and issue.id in state.confidence_by_issue:
        base = state.confidence_by_issue[issue.id]
    else:
        issue_findings = [f for f in state.findings if issue is None or f.issue_id == issue.id]
        if issue_findings:
            base = sum(f.confidence for f in issue_findings) / len(issue_findings)
        else:
            base = 0.7 if issue is not None else 0.5

    if issue is not None:
        if issue.ambiguities:
            base -= 0.1 * min(len(issue.ambiguities), 3)
        if issue.missing:
            base -= 0.1 * min(len(issue.missing), 3)

    if trigger_kind == "low_confidence":
        base = min(base, 0.45)
    elif trigger_kind in {"repeated_tool_failure", "wall_clock_timeout", "budget_exceeded"}:
        base = min(base, 0.55)
    elif trigger_kind == "policy_outside_authority":
        base = min(base, 0.75)

    return round(max(0.0, min(1.0, base)), 2)


def compose_brief(
    state: CaseFile,
    *,
    issue: CaseIssue | None,
    reason: str,
    trigger_kind: str | None = None,
) -> BriefDraft:
    """Deterministically build every HandoffBrief section from the run's CaseFile."""
    resolved_ref = state.booking_ref_by_issue.get(issue.id) if issue is not None else None
    visible_bookings: list[str]
    if issue is not None:
        visible_bookings = [resolved_ref] if (resolved_ref and resolved_ref in state.bookings) else []
    else:
        visible_bookings = sorted(state.bookings.keys())

    # 1. Evidence: findings' sources for this issue + prior tickets + side conversations.
    evidence_list: list[SourceRef] = [f.source for f in state.findings if issue is None or f.issue_id == issue.id]
    ctx = state.context.get(issue.id) if issue is not None else None
    prior_nums: list[str] = []
    if ctx is not None:
        for t in ctx.prior_tickets[:5]:
            tref = str(t.get("ticket_number") or t.get("id") or "")
            if tref:
                prior_nums.append(tref)
                evidence_list.append(
                    SourceRef(
                        kind="case_history",
                        ref=tref,
                        label=f"Prior ticket {tref} ({t.get('status', 'open')})",
                        as_of=now(),
                    )
                )
        for sc in ctx.side_conversations[:5]:
            sc_id = str(sc.get("id") or "")
            if sc_id:
                evidence_list.append(
                    SourceRef(
                        kind="supplier_system",
                        ref=sc_id,
                        label=f"Side conversation {sc_id} ({sc.get('status', 'open')})",
                        as_of=now(),
                    )
                )
    evidence = _dedup_sources(evidence_list)

    # 2. Sources checked: all tool sources read for this issue (or the run) + evidence.
    checked_list: list[SourceRef] = list(evidence)
    for step in state.steps:
        if not step.sources:
            continue
        if resolved_ref is None:
            checked_list.extend(step.sources)
        else:
            for src in step.sources:
                if (
                    src.ref == resolved_ref
                    or src.kind in {"policy_kb", "case_history", "supplier_system"}
                    or any(e.ref == src.ref for e in evidence)
                ):
                    checked_list.append(src)
    sources_checked = _dedup_sources(checked_list)

    # 3. Policies: playbook version + playbook policy rules with versions + cancellation policy.
    policies_list: list[str] = []
    pb = playbook_for_intent(issue.intent_code) if issue is not None else None
    if issue is not None and issue.id in state.plan_versions:
        policies_list.append(f"playbook:{state.plan_versions[issue.id]}")
    elif pb is not None:
        policies_list.append(f"playbook:{pb.id}@{pb.version}")

    for f in state.findings:
        if (issue is None or f.issue_id == issue.id) and f.source.kind == "policy_kb":
            code = str(f.data.get("code") or f.source.ref)
            val = f.data.get("value")
            ver = f.data.get("version")
            policies_list.append(f"{code}={val}")
            if ver:
                policies_list.append(f"{code}@{ver}")

    if pb is not None:
        for rule_code in pb.policy_rules:
            if rule_code in state.policy_rules and not any(p.startswith(f"{rule_code}=") for p in policies_list):
                policies_list.append(f"{rule_code}={state.policy_rules[rule_code]}")

    if resolved_ref and resolved_ref in state.policies:
        pol = state.policies[resolved_ref]
        policies_list.append(
            f"Cancellation policy {pol.policy_version}: {pol.current_tier.label} "
            f"(charge {format_inr(pol.current_tier.charge)})"
        )
    policies = _dedup_strings(policies_list)

    # 4. Calculations: quote breakdown + refund SLA & supplier silence arithmetic.
    calculations: list[Calculation] = []
    op = _operation_for_issue(state, resolved_ref)
    if op is not None:
        q = op.quote
        calculations.append(
            Calculation(
                label="Cancellation charge",
                value=q.breakdown.charge,
                basis=f"Quote {q.id} ({q.policy_tier_label}, policy {q.policy_version})",
            )
        )
        calculations.append(
            Calculation(
                label="Refund amount",
                value=q.breakdown.refund,
                basis=f"Quote {q.id} for {q.booking_ref}",
            )
        )
        if q.breakdown.fees.amount_minor > 0:
            calculations.append(
                Calculation(
                    label="Applicable fees",
                    value=q.breakdown.fees,
                    basis=f"Quote {q.id}",
                )
            )

    refund_ref = ""
    if issue is not None and issue.id in state.refund_results:
        refunds = state.refund_results[issue.id].get("refunds", [])
        sla_days = int(state.policy_rules.get("refund.sla.days", 7))
        if refunds:
            rf = refunds[0]
            refund_ref = str(rf.get("ref", ""))
            age_days = int(rf.get("age_days", 0))
            raw_amt = rf.get("amount") or {}
            amt = Money(
                amount_minor=int(raw_amt.get("amount_minor", 0)),
                currency=str(raw_amt.get("currency", "INR")),
            )
            calculations.append(Calculation(label="Refund amount", value=amt, basis=f"Refund {refund_ref}"))
            overdue_days = max(0, age_days - sla_days)
            sla_detail = (
                f"{age_days} days pending vs {sla_days}-day SLA ({overdue_days} days overdue)"
                if overdue_days > 0
                else f"{age_days} days pending vs {sla_days}-day SLA (within SLA)"
            )
            calculations.append(
                Calculation(
                    label="Refund SLA ageing",
                    value=sla_detail,
                    basis="Policy rule refund.sla.days",
                )
            )

    silence_threshold = float(
        state.policy_rules.get("supplier.silence.escalation_hours", DEFAULT_SUPPLIER_SILENCE_HOURS)
    )
    silent_conv_id = ""
    if ctx is not None:
        for sc in ctx.side_conversations:
            if sc.get("status") == "closed":
                continue
            hrs = float(sc.get("hours_since_supplier_reply") or 0)
            if hrs > 0:
                silent_conv_id = str(sc.get("id") or "")
                calculations.append(
                    Calculation(
                        label="Supplier silence duration",
                        value=f"{hrs:g} hours since last supplier reply (threshold: {silence_threshold:g} hours)",
                        basis="Policy rule supplier.silence.escalation_hours",
                    )
                )
                break

    # 5. Actions taken: meaningful summaries from recorded steps (not raw tool names).
    actions_raw = [_clean_action_summary(s) for s in state.steps]
    actions_taken = _dedup_strings([a for a in actions_raw if a])[:15]
    if not actions_taken:
        actions_taken = ["Reviewed agency request and prepared hand-off brief."]

    # 6. Current state & unresolved.
    state_parts: list[str] = [reason]
    if trigger_kind:
        trigger_label = trigger_kind.replace("_", " ")
        if trigger_label not in reason.lower():
            state_parts.append(f"Trigger: {trigger_label}.")
    if prior_nums:
        state_parts.append(f"Prior tickets on file: {', '.join(prior_nums)}.")
    if silent_conv_id:
        state_parts.append(f"Open supplier side conversation: {silent_conv_id}.")
    current_state = " ".join(state_parts).strip()

    unresolved_raw: list[str] = [reason]
    if issue is not None:
        unresolved_raw.extend(issue.missing)
        unresolved_raw.extend(issue.ambiguities)
    unresolved = _dedup_strings(unresolved_raw)

    # 7. Recommended next steps from playbook handoff_when & trigger.
    next_steps_raw: list[str] = []
    booking = state.bookings.get(resolved_ref) if resolved_ref else None
    hotel_part = f" with {booking.hotel}" if booking else ""

    if issue is not None and issue.intent_code == "refund_status" and refund_ref:
        next_steps_raw.append(
            f"Escalate overdue refund {refund_ref}{hotel_part} to supplier finance and confirm settlement timeline."
        )
        if silent_conv_id:
            next_steps_raw.append(
                f"Follow up on open supplier thread {silent_conv_id} "
                "and update the agency once remittance is confirmed."
            )
        else:
            next_steps_raw.append(f"Update the agency once refund {refund_ref} settles.")
    elif trigger_kind == "supplier_silence":
        next_steps_raw.append(f"Escalate unresponsive supplier{hotel_part} directly via phone or escalation contact.")
    elif trigger_kind == "policy_outside_authority":
        next_steps_raw.append(
            "Review policy exception or waiver request under supervisor authority and communicate decision to agency."
        )
    elif trigger_kind == "low_confidence":
        next_steps_raw.append("Verify booking details and agency intent manually before taking any action.")
    elif trigger_kind == "repeated_tool_failure":
        next_steps_raw.append(
            "Check upstream booking/supplier system directly after repeated automated lookup failures."
        )
    elif trigger_kind == "budget_exceeded":
        next_steps_raw.append(
            "Complete remaining investigation manually; automated run reached its per-run budget limit."
        )
    elif trigger_kind == "wall_clock_timeout":
        next_steps_raw.append("Pick up the request manually; automated processing exceeded its wall-clock time limit.")

    if pb is not None and not next_steps_raw:
        if "refund_not_found" in pb.handoff_when and issue is not None and issue.intent_code == "refund_status":
            next_steps_raw.append("Check finance ledger manually for unlinked refund records and update the agency.")
        elif pb.handoff_when:
            next_steps_raw.append(
                f"Follow {pb.id} playbook escalation procedure and follow up directly with the agency."
            )

    if not next_steps_raw:
        next_steps_raw.append("Review agency request and follow up directly with the agency.")
    recommended_next_steps = _dedup_strings(next_steps_raw)

    confidence = _compute_confidence(state, issue, trigger_kind)

    return BriefDraft(
        intent=issue.intent_code if issue is not None else "other",
        bookings=visible_bookings,
        evidence=evidence,
        sources_checked=sources_checked,
        policies=policies,
        calculations=calculations,
        actions_taken=actions_taken,
        current_state=current_state,
        unresolved=unresolved,
        recommended_next_steps=recommended_next_steps,
        confidence=confidence,
    )


def _brief_text_for_verification(draft: BriefDraft) -> str:
    parts: list[str] = [draft.current_state]
    parts.extend(draft.unresolved)
    parts.extend(draft.recommended_next_steps)
    parts.extend(draft.actions_taken)
    parts.extend(draft.policies)
    for calc in draft.calculations:
        if isinstance(calc.value, str):
            parts.append(calc.value)
        parts.append(calc.basis)
    return "\n".join(p for p in parts if p)


def _fact_free_summarize_input(draft: BriefDraft, trigger_kind: str | None) -> str:
    payload = {
        "intent": draft.intent,
        "trigger": trigger_kind or "manual_handoff",
        "has_bookings": bool(draft.bookings),
        "calculation_count": len(draft.calculations),
        "unresolved_count": len(draft.unresolved),
        "action_count": len(draft.actions_taken),
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


async def compose_brief_with_summary(
    state: CaseFile,
    hooks: NodeHooks,
    *,
    issue: CaseIssue | None,
    reason: str,
    stage: Stage,
    trigger_kind: str | None = None,
) -> BriefDraft:
    """Build a verified BriefDraft, optionally prefixing `current_state` via `handoff.summarize`."""
    template_draft = compose_brief(state, issue=issue, reason=reason, trigger_kind=trigger_kind)
    key_part = str(issue.ordinal) if issue is not None else "0"
    summarize_step_id = deterministic_id("stp", state.run_id, "handoff_summarize", key_part)
    started = time.perf_counter()

    candidate_draft = template_draft
    used_prose = False

    if state.budget.exceeded:
        await record_guardrail_step(
            state,
            hooks,
            step_id=summarize_step_id,
            stage=stage,
            kind="llm",
            name="handoff.summarize",
            summary="handoff.summarize: skipped (budget exceeded)",
            status="skipped",
            latency_ms=0,
        )
    else:
        req = ModelRequest(
            purpose="handoff.summarize",
            tier="fast",
            system=_load_summarize_prompt(),
            messages=[ChatMessage(role="user", content=_fact_free_summarize_input(template_draft, trigger_kind))],
            max_tokens=80,
            temperature=0.0,
            metadata=RequestMetadata(
                run_id=state.run_id,
                step_id=summarize_step_id,
                agency_id=state.principal.agency_id,
                module="agent",
            ),
        )
        try:
            resp = await get_gateway().complete(req)
        except MissingFixtureError:
            await record_guardrail_step(
                state,
                hooks,
                step_id=summarize_step_id,
                stage=stage,
                kind="llm",
                name="handoff.summarize",
                summary="handoff.summarize: skipped (no fixture)",
                status="skipped",
                latency_ms=round((time.perf_counter() - started) * 1000),
            )
        except (ProblemError, Exception):
            await record_guardrail_step(
                state,
                hooks,
                step_id=summarize_step_id,
                stage=stage,
                kind="llm",
                name="handoff.summarize",
                summary="handoff.summarize: skipped (unavailable)",
                status="skipped",
                latency_ms=round((time.perf_counter() - started) * 1000),
            )
        else:
            state.budget.spent_minor += resp.cost.amount_minor
            prose = " ".join((resp.text or "").split())
            if prose and _AI_MENTION_RE.search(prose):
                await record_guardrail_step(
                    state,
                    hooks,
                    step_id=summarize_step_id,
                    stage=stage,
                    kind="llm",
                    name="handoff.summarize",
                    summary="handoff.summarize: skipped (disallowed AI mention)",
                    status="skipped",
                    cost=resp.cost,
                    latency_ms=resp.latency_ms or round((time.perf_counter() - started) * 1000),
                )
            else:
                await record_guardrail_step(
                    state,
                    hooks,
                    step_id=summarize_step_id,
                    stage=stage,
                    kind="llm",
                    name="handoff.summarize",
                    summary="handoff.summarize: composed brief framing" if prose else "handoff.summarize: empty",
                    status="ok",
                    cost=resp.cost,
                    latency_ms=resp.latency_ms or round((time.perf_counter() - started) * 1000),
                )
                if prose:
                    candidate_draft = template_draft.model_copy(
                        update={"current_state": f"{prose} {template_draft.current_state}".strip()}
                    )
                    used_prose = True

    # Verify every claim in the brief text fields against the CaseFile.
    v_started = time.perf_counter()
    v_res = verifier.verify(state, _brief_text_for_verification(candidate_draft))
    if v_res.ok:
        await record_guardrail_step(
            state,
            hooks,
            step_id=deterministic_id("stp", state.run_id, "brief_claim_verifier", key_part),
            stage=stage,
            kind="guardrail",
            name="brief_claim_verifier",
            summary="brief_claim_verifier: ok",
            status="ok",
            latency_ms=round((time.perf_counter() - v_started) * 1000),
        )
        return candidate_draft

    await record_guardrail_step(
        state,
        hooks,
        step_id=deterministic_id("stp", state.run_id, "brief_claim_verifier", key_part, "initial"),
        stage=stage,
        kind="guardrail",
        name="brief_claim_verifier",
        summary=f"brief_claim_verifier: rejected: {', '.join(v_res.unsupported)}",
        status="error",
        latency_ms=round((time.perf_counter() - v_started) * 1000),
    )

    if used_prose:
        fb_started = time.perf_counter()
        fb_res = verifier.verify(state, _brief_text_for_verification(template_draft))
        await record_guardrail_step(
            state,
            hooks,
            step_id=deterministic_id("stp", state.run_id, "brief_claim_verifier", key_part, "fallback"),
            stage=stage,
            kind="guardrail",
            name="brief_claim_verifier",
            summary="brief_claim_verifier: ok (template fallback)"
            if fb_res.ok
            else f"brief_claim_verifier: template flagged {', '.join(fb_res.unsupported)}",
            status="ok" if fb_res.ok else "error",
            latency_ms=round((time.perf_counter() - fb_started) * 1000),
        )
        return template_draft

    return template_draft


def should_escalate(
    state: CaseFile,
    *,
    issue: CaseIssue | None,
    reason: str,
    trigger_kind: str | None,
    confidence: float,
) -> bool:
    """Decide whether to escalate (`cases.escalate_ticket`) vs route (`cases.route_ticket`)."""
    if trigger_kind in ESCALATION_TRIGGERS:
        return True
    if confidence < LOW_CONFIDENCE_THRESHOLD:
        return True
    if _ESCALATE_REASON_RE.search(reason):
        return True
    if issue is not None and state.trigger_by_issue.get(issue.id) in ESCALATION_TRIGGERS:
        return True
    return False


def routing_hints_for_issue(state: CaseFile, issue: CaseIssue | None) -> dict[str, str]:
    """Build `RoutingHints` dict (`skill`, `region`) obeying `extra='forbid'`."""
    hints: dict[str, str] = {}
    if issue is not None:
        hints["skill"] = _INTENT_SKILL.get(issue.intent_code, "operations")
        ref = state.booking_ref_by_issue.get(issue.id)
        booking = state.bookings.get(ref) if ref else None
        if booking is not None:
            region = _CITY_REGION.get(booking.city.strip().lower())
            if region is not None:
                hints["region"] = region
        else:
            for city in state.cities_by_issue.get(issue.id, []):
                region = _CITY_REGION.get(city.strip().lower())
                if region is not None:
                    hints["region"] = region
                    break
    else:
        hints["skill"] = "operations"
    return hints
