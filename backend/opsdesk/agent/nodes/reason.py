"""Reason stage: quote cancel_booking, build option 1, and enforce explicit_request_first guardrail."""

from __future__ import annotations

from opsdesk.agent import persistence, registry
from opsdesk.agent.casefile import CaseFile
from opsdesk.agent.events import (
    OperationUpdatedEvent,
    OptionsPresentedData,
    OptionsPresentedEvent,
    StageChangedData,
    StageChangedEvent,
    StepCompletedEvent,
)
from opsdesk.agent.nodes import NodeHooks, deterministic_id, format_inr
from opsdesk.agent.schemas import CaseIssue, LedgerQuote, ResolutionOption
from opsdesk.agent.standins import QuoteOperationOutput, tools_for_runtime
from opsdesk.core.errors import ProblemError


def enforce_requested_cancellation_first(
    issue: CaseIssue,
    options: list[ResolutionOption],
    quote: LedgerQuote | None = None,
) -> list[ResolutionOption]:
    """Guardrail `cancellation.explicit_request_first`:
    When the explicit request is a cancellation, rank 1 must be that cancellation with its exact quote.
    """
    if issue.explicit_request not in ("cancel_booking", "cancel_item"):
        return sorted(options, key=lambda o: o.rank)

    requested = [o for o in options if o.kind == "cancel" and o.is_requested_action and not o.is_retention_offer]
    if not requested:
        raise ProblemError(
            "policy_violation",
            detail="Explicit cancellation request must include the requested cancellation option.",
        )

    primary = sorted(requested, key=lambda o: o.rank)[0]
    if quote is not None:
        if primary.charge is None or primary.charge.amount_minor != quote.breakdown.charge.amount_minor:
            raise ProblemError(
                "policy_violation",
                detail="Requested cancellation option charge must match the ledger quote exactly.",
            )

    others = [o for o in sorted(options, key=lambda o: o.rank) if o.id != primary.id]
    ordered = [primary, *others]
    return [opt.model_copy(update={"rank": idx + 1}) for idx, opt in enumerate(ordered)]


async def run(state: CaseFile, hooks: NodeHooks) -> CaseFile:
    principal = state.principal.to_principal()
    state.stage = "reason"
    hooks.emit(state.session_id, StageChangedEvent(data=StageChangedData(run_id=state.run_id, stage="reason")))

    ref = state.target_booking_ref
    issue = state.issues[0] if state.issues else None
    if ref is None or issue is None:
        state.route = "handoff"
        state.handoff_reason = "No booking available to quote."
        return state

    call = await registry.execute(
        "transactions.quote_operation",
        {
            "operation_type": "cancel_booking",
            "booking_ref": ref,
            "session_id": state.session_id,
        },
        principal=principal,
        stage="reason",
        run_id=state.run_id,
        step_id=deterministic_id("stp", state.run_id, "reason", issue.id),
        session_id=state.session_id,
        tools=tools_for_runtime(),
    )
    state.steps.append(call.step)
    state.step_counter += 1
    await persistence.upsert_step(principal, call.step)
    hooks.emit(state.session_id, StepCompletedEvent(data=call.step))

    if not call.result.ok or not isinstance(call.result.data, QuoteOperationOutput):
        state.route = "handoff"
        state.handoff_reason = f"Could not quote cancellation for {ref}."
        return state

    quoted = call.result.data
    quote = quoted.quote
    op = quoted.operation

    state.operations = [existing for existing in state.operations if existing.id != op.id] + [op]

    option = ResolutionOption(
        id=deterministic_id("rop", state.run_id, issue.id, "cancel"),
        issue_id=issue.id,
        kind="cancel",
        title=f"Cancel {ref} under policy ({quote.policy_tier_label})",
        explanation=(
            f"Cancels booking {ref} under the {quote.policy_tier_label} tier: "
            f"charge {format_inr(quote.breakdown.charge)}, refund {format_inr(quote.breakdown.refund)}."
        ),
        quote_id=quote.id,
        charge=quote.breakdown.charge,
        is_requested_action=True,
        is_retention_offer=False,
        recommended=True,
        rank=1,
    )
    validated_options = enforce_requested_cancellation_first(issue, [option], quote=quote)
    state.options_by_issue[issue.id] = validated_options

    for opt in validated_options:
        await persistence.upsert_option(principal, opt, state.run_id)

    hooks.emit(state.session_id, OperationUpdatedEvent(data=op))
    hooks.emit(
        state.session_id, OptionsPresentedEvent(data=OptionsPresentedData(issue_id=issue.id, options=validated_options))
    )

    if state.budget.exceeded:
        state.route = "handoff"
        state.handoff_reason = "Run budget limit reached."
    else:
        state.route = "continue"
    return state
