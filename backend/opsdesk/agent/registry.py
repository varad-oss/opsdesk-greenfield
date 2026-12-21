"""Tool registry and executor (contract §11). Every tool the agent uses goes through `execute`.

The executor runs a tool as the end user (`acting_as="ai_agent"`), refuses what the stage or the role does not allow,
retries `upstream_unavailable` (and time-outs) at most twice with the same idempotency key, and returns the
`AgentStep` the trace shows. `ToolSpec` itself enforces the spec rules when each module builds its list.
"""

import asyncio
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from importlib import import_module
from typing import Any

from pydantic import ValidationError

from opsdesk.agent.schemas import AgentStep, Stage
from opsdesk.ai.public import ToolSchema
from opsdesk.core import tenancy
from opsdesk.core.errors import Problem, ProblemError
from opsdesk.core.ids import new_id
from opsdesk.core.tenancy import Principal
from opsdesk.core.time import now
from opsdesk.core.tools import SideEffect, ToolContext, ToolResult, ToolSpec
from opsdesk.core.types import ActorRef
from opsdesk.modules import MODULES
from opsdesk.platform import public as platform

MAX_RETRIES = 2

# What each stage may do. Specialists only read; only execute may transact (contract §11.1 rule 3).
STAGE_SIDE_EFFECTS: dict[Stage, frozenset[SideEffect]] = {
    "understand": frozenset({"read", "compute"}),
    "resolve_context": frozenset({"read"}),
    "plan": frozenset({"read"}),
    "investigate": frozenset({"read", "compute"}),
    "analyse_documents": frozenset({"read", "compute"}),
    "reason": frozenset({"read", "compute", "propose"}),
    "converse": frozenset({"read", "propose", "communicate", "write"}),
    "execute": frozenset({"read", "write", "communicate", "transact"}),
    "verify": frozenset({"read"}),
    "handoff": frozenset({"read", "write", "communicate"}),
    "done": frozenset(),
}


def load_tools(modules: Iterable[str] = MODULES) -> dict[str, ToolSpec]:
    """Every module's `TOOLS`, keyed by name. A tool must be named after the module that owns it."""
    tools: dict[str, ToolSpec] = {}
    for module in modules:
        try:
            specs = import_module(f"opsdesk.{module}.tools").TOOLS
        except ModuleNotFoundError as missing:
            if missing.name != f"opsdesk.{module}.tools":
                raise
            continue
        for spec in specs:
            if spec.name.split(".", 1)[0] != module:
                raise ValueError(f"{spec.name} is listed by {module}; tools are named after their module")
            if spec.name in tools:
                raise ValueError(f"tool {spec.name} is registered twice")
            tools[spec.name] = spec
        # Contract §11.2 assigns a single research tool to Knowledge.
        if module == "knowledge":
            from opsdesk.knowledge.public import WEB_SEARCH

            if WEB_SEARCH.name != "research.web_search":
                raise ValueError("unexpected research tool name")
            if WEB_SEARCH.name in tools:
                raise ValueError(f"tool {WEB_SEARCH.name} is registered twice")
            tools[WEB_SEARCH.name] = WEB_SEARCH
    return tools


@lru_cache
def registry() -> Mapping[str, ToolSpec]:
    return load_tools()


def allowed(spec: ToolSpec, stage: Stage) -> bool:
    return spec.side_effect in STAGE_SIDE_EFFECTS[stage]


def model_tools(stage: Stage, tools: Mapping[str, ToolSpec] | None = None) -> list[ToolSchema]:
    """The tools offered to the model at this stage. `model_visible=False` tools are never offered."""
    specs = (tools or registry()).values()
    return [
        ToolSchema(name=s.name, description=s.description, input_schema=s.input_model.model_json_schema())
        for s in sorted(specs, key=lambda s: s.name)
        if s.model_visible and allowed(s, stage)
    ]


@dataclass(frozen=True)
class ToolCall:
    result: ToolResult[Any]
    step: AgentStep
    attempts: int


async def execute(
    name: str,
    arguments: Mapping[str, Any],
    *,
    principal: Principal,
    stage: Stage,
    run_id: str,
    step_id: str | None = None,
    session_id: str | None = None,
    ticket_id: str | None = None,
    from_model: bool = False,
    tools: Mapping[str, ToolSpec] | None = None,
) -> ToolCall:
    """Run one tool call. Never raises for a refused or failed call: the error is in `result.error`.

    Pass the same `step_id` when a node re-runs after a crash, so the idempotency key stays the same.
    """
    started = time.perf_counter()
    step_id = step_id or new_id("stp")
    acting = principal.as_ai_agent()
    ctx = ToolContext(
        principal=acting,
        run_id=run_id,
        step_id=step_id,
        session_id=session_id,
        ticket_id=ticket_id,
        idempotency_key=f"{run_id}:{step_id}:{name}",
        trace_id=run_id,
        now=now(),
    )

    def done(result: ToolResult[Any] | None, attempts: int, guardrail: bool = False) -> ToolCall:
        assert result is not None
        step = AgentStep(
            id=step_id,
            run_id=run_id,
            stage=stage,
            kind="guardrail" if guardrail else "tool",
            name=name,
            summary=result.summary,
            status="ok" if result.ok else "error",
            latency_ms=round((time.perf_counter() - started) * 1000),
            sources=result.sources,
            at=ctx.now,
        )
        return ToolCall(result, step, attempts)

    def refuse(code: str, detail: str) -> ToolResult[Any]:
        problem = ProblemError(code, detail=detail).to_problem()
        return ToolResult(ok=False, error=problem, as_of=ctx.now, summary=detail[:200])

    spec = (tools or registry()).get(name)
    if spec is None:
        refusal = refuse("not_found", f"There is no tool named {name}.")
    elif from_model and not spec.model_visible:
        refusal = refuse("policy_violation", f"{name} is not available to the model.")
    elif not allowed(spec, stage):
        refusal = refuse("policy_violation", f"{name} ({spec.side_effect}) is not allowed in the {stage} stage.")
    elif acting.role not in spec.allowed_roles:
        refusal = refuse("forbidden", f"{name} is not available to the {acting.role} role.")
    else:
        refusal = None
    if spec is None or refusal is not None:
        await _audit("agent.tool_refused", ctx, name, refusal)
        return done(refusal, 0, guardrail=True)

    try:
        data = spec.input_model.model_validate(dict(arguments))
    except ValidationError as invalid:
        return done(refuse("validation_failed", f"{name}: {invalid.errors()[0]['msg']}"), 0)

    attempts = 0
    while True:
        attempts += 1
        result = await _attempt(spec, ctx, data)
        retryable = result.error is not None and result.error.code == "upstream_unavailable"
        if not retryable or attempts > MAX_RETRIES:
            break
    if spec.side_effect not in ("read", "compute"):
        await _audit("agent.tool_called", ctx, name, result)
    return done(result, attempts)


async def _attempt(spec: ToolSpec, ctx: ToolContext, data: Any) -> ToolResult[Any]:
    try:
        async with asyncio.timeout(spec.timeout_s):
            return await spec.handler(ctx, data)
    except TimeoutError:
        problem = ProblemError("upstream_unavailable", detail=f"{spec.name} timed out after {spec.timeout_s:g} s")
    except ProblemError as error:  # handlers built without core.tools.guarded may raise
        problem = error
    return ToolResult(ok=False, error=problem.to_problem(), as_of=ctx.now, summary=problem.detail[:200])


async def _audit(action: str, ctx: ToolContext, name: str, result: ToolResult[Any] | None) -> None:
    error: Problem | None = result.error if result else None
    data: dict[str, Any] = {
        "tool": name,
        "run_id": ctx.run_id,
        "step_id": ctx.step_id,
        "ok": bool(result and result.ok),
    }
    if error:
        data["error"] = error.code
    with tenancy.use(ctx.principal):
        await platform.audit(action, "agent_run", ctx.run_id, data, ActorRef.from_principal(ctx.principal))
