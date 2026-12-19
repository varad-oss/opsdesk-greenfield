"""Plan stage: instantiate versioned playbooks per issue and optionally run one bounded plan.adapt call."""

from __future__ import annotations

import json
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import structlog
from pydantic import BaseModel, Field

from opsdesk.agent import handoff_composer, persistence
from opsdesk.agent.casefile import CaseFile, PlanAdaptationRecord, PlanStep
from opsdesk.agent.events import StageChangedData, StageChangedEvent, StepCompletedEvent
from opsdesk.agent.nodes import NodeHooks, deterministic_id
from opsdesk.agent.playbooks import Playbook, PlaybookStepDef, playbook_for_intent
from opsdesk.agent.schemas import AgentStep, CaseIssue
from opsdesk.ai.public import ChatMessage, ModelRequest, RequestMetadata, get_gateway
from opsdesk.core.errors import ProblemError
from opsdesk.core.time import now

log = structlog.get_logger(__name__)

_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "plan_adapt.md"
_UNRESOLVED_PLACEHOLDER_RE = re.compile(r"\{[a-zA-Z0-9_]+\}")


class PlanAdaptationItem(BaseModel):
    issue_ordinal: int = Field(ge=1)
    action: Literal["skip", "add"]
    step_key: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class PlanAdaptOutput(BaseModel):
    adaptations: list[PlanAdaptationItem] = Field(default_factory=list)


@lru_cache
def _load_prompt() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8").strip()


def _substitute_args(template: dict[str, Any], values: dict[str, str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, val in template.items():
        if isinstance(val, str):
            rendered = val
            for placeholder, replacement in values.items():
                rendered = rendered.replace("{" + placeholder + "}", replacement)
            if _UNRESOLVED_PLACEHOLDER_RE.search(rendered):
                raise ValueError(f"Unresolved placeholder in playbook arg '{key}': {rendered!r}")
            out[key] = rendered
        else:
            out[key] = val
    return out


def _instantiate_step(
    issue: CaseIssue,
    pb: Playbook,
    step_def: PlaybookStepDef,
    id_map: dict[str, str],
    substitutions: dict[str, str],
) -> PlanStep:
    return PlanStep(
        id=id_map[step_def.id],
        step_key=step_def.id,
        issue_id=issue.id,
        playbook_id=pb.id,
        playbook_version=pb.version,
        tool=step_def.tool,
        args=_substitute_args(step_def.args, substitutions),
        optional=step_def.optional,
        depends_on=[id_map[dep] for dep in step_def.depends_on if dep in id_map],
        status="pending",
    )


def instantiate_playbook(issue: CaseIssue, pb: Playbook, booking_ref: str) -> list[PlanStep]:
    """Instantiate a playbook's steps into concrete `PlanStep`s for one issue."""
    id_map = {step_def.id: f"{issue.id}:{step_def.id}" for step_def in pb.steps}
    substitutions = {"booking_ref": booking_ref}
    return [_instantiate_step(issue, pb, step_def, id_map, substitutions) for step_def in pb.steps]


def build_plan_adapt_payload(
    state: CaseFile,
    planned_issues: list[tuple[CaseIssue, Playbook, list[PlanStep]]],
) -> dict[str, Any]:
    """Build a deterministic, ID-free, timestamp-free payload for `plan.adapt`."""
    entries: list[dict[str, Any]] = []
    for issue, pb, steps in planned_issues:
        ref = state.booking_ref_by_issue.get(issue.id)
        booking = state.bookings.get(ref) if ref else None
        ctx = state.context.get(issue.id)
        entries.append(
            {
                "ordinal": issue.ordinal,
                "intent_code": issue.intent_code,
                "explicit_request": issue.explicit_request,
                "playbook_id": pb.id,
                "playbook_version": pb.version,
                "booking_status": booking.status if booking else "unknown",
                "has_side_conversations": bool(ctx and ctx.side_conversations),
                "steps": [{"step_key": s.step_key, "tool": s.tool, "optional": s.optional} for s in steps],
            }
        )
    return {"issues": entries}


def build_plan_adapt_request(
    payload: dict[str, Any],
    *,
    run_id: str | None = None,
    step_id: str | None = None,
    agency_id: str | None = None,
) -> ModelRequest:
    """Build the ModelRequest passed to `ModelGateway.structured(..., PlanAdaptOutput)`."""
    return ModelRequest(
        purpose="plan.adapt",
        tier="fast",
        system=_load_prompt(),
        messages=[ChatMessage(role="user", content=json.dumps(payload, sort_keys=True, ensure_ascii=False))],
        metadata=RequestMetadata(
            run_id=run_id,
            step_id=step_id,
            agency_id=agency_id,
            module="agent",
        ),
    )


def build_plan_adapt_structured_request(
    payload: dict[str, Any],
    *,
    run_id: str | None = None,
    step_id: str | None = None,
    agency_id: str | None = None,
) -> ModelRequest:
    """Build the exact post-schema-suffix ModelRequest that `ModelGateway.structured` hashes."""
    req = build_plan_adapt_request(payload, run_id=run_id, step_id=step_id, agency_id=agency_id)
    system = (
        f"{req.system}\n\nReply with one JSON object only, matching this JSON Schema:\n"
        f"{json.dumps(PlanAdaptOutput.model_json_schema(), sort_keys=True)}"
    ).strip()
    return req.model_copy(update={"system": system})


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    started = time.perf_counter()
    principal = state.principal.to_principal()
    state.stage = "plan"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="plan")))

    if await handoff_composer.check_wall_clock(state, hooks, stage="plan"):
        return state

    state.plan = []
    state.plan_versions = {}
    state.plan_adaptations = []

    planned_issues: list[tuple[CaseIssue, Playbook, list[PlanStep]]] = []
    pb_by_issue: dict[str, Playbook] = {}

    for issue in state.issues:
        ref = state.booking_ref_by_issue.get(issue.id)
        if not ref:
            continue
        # Secondary transactional requests beyond the first actionable one are queued for handoff.
        if (
            issue.explicit_request in ("cancel_booking", "cancel_item", "change_dates")
            and state.actionable_issue_id is not None
            and issue.id != state.actionable_issue_id
        ):
            continue

        pb = playbook_for_intent(issue.intent_code)
        if pb is None:
            if issue.id not in state.handoff_reasons_by_issue:
                label = issue.intent_code.replace("_", " ")
                state.handoff_reasons_by_issue[issue.id] = (
                    f"Request ({label}) has no automated playbook and requires an operations specialist."
                )
            continue

        instantiated = instantiate_playbook(issue, pb, ref)
        state.plan.extend(instantiated)
        state.plan_versions[issue.id] = f"{pb.id}@{pb.version}"
        pb_by_issue[issue.id] = pb
        planned_issues.append((issue, pb, instantiated))

    adapt_note: str | None = None
    has_optional = any(s.optional for _, _, steps in planned_issues for s in steps)

    if planned_issues and has_optional and not state.budget.exceeded:
        adapt_started = time.perf_counter()
        adapt_step_id = deterministic_id("stp", state.run_id, "plan", "adapt")
        payload = build_plan_adapt_payload(state, planned_issues)
        req = build_plan_adapt_request(
            payload,
            run_id=state.run_id,
            step_id=adapt_step_id,
            agency_id=principal.agency_id,
        )
        budget_hit = False
        try:
            parsed = await get_gateway().structured(req, PlanAdaptOutput)
            _apply_adaptations(state, planned_issues, parsed)
            applied = [a for a in state.plan_adaptations if a.action != "ignored"]
            ignored = [a for a in state.plan_adaptations if a.action == "ignored"]
            adapt_step = AgentStep(
                id=adapt_step_id,
                run_id=state.run_id,
                stage="plan",
                kind="llm",
                name="plan.adapt",
                summary=f"plan.adapt proposed {len(parsed.adaptations)} change(s): "
                f"{len(applied)} applied, {len(ignored)} ignored",
                status="ok",
                latency_ms=round((time.perf_counter() - adapt_started) * 1000),
                at=now(),
            )
        except (ProblemError, TimeoutError, Exception) as exc:
            log.warning("plan_adapt_fallback", run_id=state.run_id, error=str(exc))
            budget_hit = isinstance(exc, ProblemError) and exc.code == "budget_exceeded"
            adapt_note = (
                "plan.adapt exceeded run budget" if budget_hit else "plan.adapt unavailable; kept default playbook plan"
            )
            adapt_step = AgentStep(
                id=adapt_step_id,
                run_id=state.run_id,
                stage="plan",
                kind="llm",
                name="plan.adapt",
                summary=adapt_note,
                status="error",
                latency_ms=round((time.perf_counter() - adapt_started) * 1000),
                at=now(),
            )
        state.steps.append(adapt_step)
        state.step_counter += 1
        await persistence.upsert_step(principal, adapt_step)
        hooks.emit(state.session_id, StepCompletedEvent(data=adapt_step))
        if budget_hit:
            await handoff_composer.trigger_budget_handoff(
                state,
                hooks,
                stage="plan",
                detail="Run budget limit exceeded during planning; handing off to an operations specialist.",
            )
            return state

    # Record one AgentStep per issue naming playbook id + version and every adaptation with its reason.
    elapsed_ms = round((time.perf_counter() - started) * 1000)
    for issue in state.issues:
        pb = pb_by_issue.get(issue.id)
        if pb is None:
            summary = f"Issue {issue.ordinal} ({issue.intent_code}): no playbook instantiated; routed to handoff"
            step_status: Literal["ok", "error", "skipped"] = "skipped"
        else:
            issue_adaptations = [a for a in state.plan_adaptations if a.issue_ordinal == issue.ordinal]
            parts = [f"Issue {issue.ordinal}: playbook {pb.id}@{pb.version}"]
            if issue_adaptations:
                adapt_str = "; ".join(f"{a.action} {a.step_key} ({a.reason})" for a in issue_adaptations)
                parts.append(f"adaptations: {adapt_str}")
            elif adapt_note:
                parts.append(adapt_note)
            else:
                parts.append("no adaptations")
            summary = " — ".join(parts)
            step_status = "ok"

        step = AgentStep(
            id=deterministic_id("stp", state.run_id, "plan", str(issue.ordinal)),
            run_id=state.run_id,
            stage="plan",
            kind="decision",
            name="plan",
            summary=summary,
            status=step_status,
            latency_ms=elapsed_ms,
            at=now(),
        )
        state.steps.append(step)
        state.step_counter += 1
        await persistence.upsert_step(principal, step)
        hooks.emit(state.session_id, StepCompletedEvent(data=step))

    has_pending = any(s.status == "pending" for s in state.plan)
    if state.budget.exceeded:
        await handoff_composer.trigger_budget_handoff(state, hooks, stage="plan")
    elif has_pending:
        state.route = "continue"
    else:
        state.route = "handoff"
        if not state.handoff_reason:
            state.handoff_reason = "No automated playbook steps available for this request."
    return state


def _apply_adaptations(
    state: CaseFile,
    planned_issues: list[tuple[CaseIssue, Playbook, list[PlanStep]]],
    output: PlanAdaptOutput,
) -> None:
    by_ordinal = {issue.ordinal: (issue, pb, steps) for issue, pb, steps in planned_issues}
    for item in output.adaptations:
        entry = by_ordinal.get(item.issue_ordinal)
        if entry is None:
            state.plan_adaptations.append(
                PlanAdaptationRecord(
                    issue_ordinal=item.issue_ordinal,
                    step_key=item.step_key,
                    action="ignored",
                    reason=f"Unknown issue ordinal {item.issue_ordinal}: {item.reason}",
                )
            )
            continue

        issue, pb, steps = entry
        optional_defs = pb.optional_steps()
        step_by_key = {s.step_key: s for s in steps}

        if item.action == "skip":
            target = step_by_key.get(item.step_key)
            if target is not None and target.optional and target.status == "pending":
                target.status = "skipped"
                target.reason = item.reason
                state.plan_adaptations.append(
                    PlanAdaptationRecord(
                        issue_ordinal=item.issue_ordinal,
                        step_key=item.step_key,
                        action="skip",
                        reason=item.reason,
                    )
                )
            else:
                state.plan_adaptations.append(
                    PlanAdaptationRecord(
                        issue_ordinal=item.issue_ordinal,
                        step_key=item.step_key,
                        action="ignored",
                        reason=f"Ignored skip on non-optional or unknown step '{item.step_key}'",
                    )
                )
        elif item.action == "add":
            opt_def = optional_defs.get(item.step_key)
            existing = step_by_key.get(item.step_key)
            if opt_def is not None and existing is not None and existing.status == "skipped":
                existing.status = "pending"
                existing.reason = item.reason
                state.plan_adaptations.append(
                    PlanAdaptationRecord(
                        issue_ordinal=item.issue_ordinal,
                        step_key=item.step_key,
                        action="add",
                        reason=item.reason,
                    )
                )
            elif opt_def is not None and existing is None:
                ref = state.booking_ref_by_issue.get(issue.id, "")
                id_map = {step_def.id: f"{issue.id}:{step_def.id}" for step_def in pb.steps}
                new_step = _instantiate_step(issue, pb, opt_def, id_map, {"booking_ref": ref})
                new_step.reason = item.reason
                steps.append(new_step)
                state.plan.append(new_step)
                state.plan_adaptations.append(
                    PlanAdaptationRecord(
                        issue_ordinal=item.issue_ordinal,
                        step_key=item.step_key,
                        action="add",
                        reason=item.reason,
                    )
                )
            else:
                state.plan_adaptations.append(
                    PlanAdaptationRecord(
                        issue_ordinal=item.issue_ordinal,
                        step_key=item.step_key,
                        action="ignored",
                        reason=f"Ignored add on unknown or already-active step '{item.step_key}'",
                    )
                )
