import asyncio
from typing import Any

import pytest
from pydantic import BaseModel

from opsdesk.agent import registry
from opsdesk.agent.registry import STAGE_SIDE_EFFECTS, execute, load_tools, model_tools
from opsdesk.core.errors import ProblemError
from opsdesk.core.testing import DEMO_PRINCIPALS
from opsdesk.core.tools import SideEffect, ToolContext, ToolOutput, ToolResult, ToolSpec, guarded
from opsdesk.core.types import SourceRef
from opsdesk.platform.testing import audit_log, clear_audit_log

ALL_STAFF = frozenset({"agency_user", "ops_agent", "ops_lead", "escalation_manager", "admin"})


class Echo(BaseModel):
    text: str


def fake(name: str, side_effect: SideEffect, action: Any, **more: Any) -> ToolSpec:
    return ToolSpec(
        name=name,
        description="test tool",
        input_model=Echo,
        output_model=Echo,
        side_effect=side_effect,
        requires_consent=side_effect == "transact",
        allowed_roles=more.pop("roles", ALL_STAFF),
        idempotent=side_effect not in ("read", "compute", "propose"),
        model_visible=more.pop("model_visible", side_effect != "transact"),
        source_kind="booking_system",
        owner="M1",
        handler=guarded(more.pop("roles_check", ALL_STAFF), action),
        **more,
    )


async def echo(ctx: ToolContext, data: Echo) -> ToolOutput[Echo]:
    return ToolOutput(
        data, f"echo {data.text}", [SourceRef(kind="booking_system", ref="TBOH-418230", label="Booking", as_of=ctx.now)]
    )


def call(name: str, tools: dict[str, ToolSpec] | None = None, **kw: Any) -> Any:
    arguments = kw.pop("arguments", {"text": "hi"})
    args: dict[str, Any] = {"principal": DEMO_PRINCIPALS["priya_mns"], "stage": "investigate", "run_id": "run_t"} | kw
    return execute(name, arguments, tools=tools, **args)


@pytest.fixture(autouse=True)
async def fresh(migrated_db: None) -> None:
    await clear_audit_log()


def test_registry_loads_every_module_and_follows_the_safety_rules() -> None:
    tools = load_tools()
    assert {"cases.get_ticket", "sla.get_ticket_sla", "agent.create_handoff_brief"} <= set(tools)
    for spec in tools.values():
        if spec.side_effect in ("write", "communicate", "transact"):
            assert spec.idempotent, spec.name
        if spec.side_effect == "transact":
            assert spec.requires_consent and not spec.model_visible, spec.name
    with pytest.raises(ValueError, match="never offered"):
        fake("transactions.execute_thing", "transact", echo, model_visible=True)


@pytest.mark.real_m3_tools
async def test_research_is_discovered_and_still_gated(monkeypatch: pytest.MonkeyPatch) -> None:
    from functools import partial

    import httpx

    from opsdesk.agent.standins import tools_for_runtime
    from opsdesk.core.config import get_settings
    from opsdesk.knowledge.public import WEB_SEARCH

    name = "research.web_search"
    assert name not in load_tools(["travel"])
    assert load_tools(["knowledge"])[name] is WEB_SEARCH
    assert tools_for_runtime()[name] is WEB_SEARCH
    with pytest.raises(ValueError, match="registered twice"):
        load_tools(["knowledge", "knowledge"])

    requests = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"web": {"results": [{"url": "https://example.org/status"}]}})

    monkeypatch.setattr(httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(handle)))
    monkeypatch.setenv("OPSDESK_BRAVE_SEARCH_API_KEY", "test-only")
    args = {"airport": "DXB", "topic": "airspace closure"}
    monkeypatch.setattr(get_settings(), "web_research_enabled", False)
    disabled = await call(name, arguments=args, from_model=True)
    assert disabled.result.error is not None
    assert disabled.result.error.code == "forbidden" and "not enabled" in disabled.result.summary
    assert not requests

    monkeypatch.setattr(get_settings(), "web_research_enabled", True)
    enabled = await call(name, arguments=args, from_model=True)
    assert enabled.result.ok and enabled.result.data.flagged and not enabled.result.data.verified
    assert len(requests) == 1 and enabled.result.sources[0].kind == "web"


def test_allowlists_never_offer_hidden_or_disallowed_tools() -> None:
    tools = {s.name: s for s in [fake("x.read_a", "read", echo), fake("x.write_b", "write", echo),
                                 fake("x.pay_c", "transact", echo)]}  # fmt: skip
    assert [t.name for t in model_tools("investigate", tools)] == ["x.read_a"]
    assert [t.name for t in model_tools("converse", tools)] == ["x.read_a", "x.write_b"]
    assert [t.name for t in model_tools("execute", tools)] == ["x.read_a", "x.write_b"]  # transact stays hidden
    assert "transact" not in STAGE_SIDE_EFFECTS["converse"]
    assert all(s <= {"read", "compute"} for k, s in STAGE_SIDE_EFFECTS.items() if k in ("investigate", "verify"))
    schema = model_tools("plan")[0]
    assert schema.input_schema["type"] == "object"


async def test_stage_allowlist_and_model_visibility_are_enforced() -> None:
    tools = {s.name: s for s in [fake("x.write_b", "write", echo), fake("x.pay_c", "transact", echo)]}
    blocked = await call("x.write_b", tools, stage="investigate")
    assert blocked.result.error.code == "policy_violation" and blocked.step.kind == "guardrail"
    assert blocked.attempts == 0

    hidden = await call("x.pay_c", tools, stage="execute", from_model=True)
    assert hidden.result.error.code == "policy_violation"
    assert (await call("x.pay_c", tools, stage="execute")).result.ok  # the deterministic node may call it

    unknown = await call("x.nope", tools)
    assert unknown.result.error.code == "not_found"
    refused = await audit_log("agent_run", "run_t")
    assert [e.action for e in refused].count("agent.tool_refused") == 3


async def test_role_refusal_runs_as_the_end_user() -> None:
    seen: list[Any] = []

    async def record(ctx: ToolContext, data: Echo) -> ToolOutput[Echo]:
        seen.append(ctx.principal)
        return ToolOutput(data, "ok")

    tools = {"x.read_a": fake("x.read_a", "read", record, roles=frozenset({"ops_agent"}))}
    refused = await call("x.read_a", tools)
    assert refused.result.error.code == "forbidden" and not seen

    ok = await call("x.read_a", tools, principal=DEMO_PRINCIPALS["anita"])
    assert ok.result.ok and seen[0].acting_as == "ai_agent" and seen[0].user_id == DEMO_PRINCIPALS["anita"].user_id


async def test_cross_agency_reference_is_surfaced_as_not_found(demo_world: None) -> None:
    own = await call("cases.get_ticket", arguments={"ticket_id": "tkt_10988"})
    assert own.result.ok and own.step.status == "ok" and own.step.sources

    foreign = await call("cases.get_ticket", principal=DEMO_PRINCIPALS["arjun_bnr"],
                         arguments={"ticket_id": "tkt_10988"})  # fmt: skip
    assert not foreign.result.ok and foreign.result.error.code == "not_found"
    assert foreign.result.data is None and foreign.step.status == "error"


async def test_retries_upstream_failures_with_the_same_key() -> None:
    keys: list[str] = []

    async def flaky(ctx: ToolContext, data: Echo) -> ToolOutput[Echo]:
        keys.append(ctx.idempotency_key)
        if len(keys) < 3:
            raise ProblemError("upstream_unavailable")
        return ToolOutput(data, "done")

    tools = {"x.write_b": fake("x.write_b", "write", flaky)}
    first = await call("x.write_b", tools, stage="execute", step_id="stp_fixed")
    assert first.result.ok and first.attempts == 3
    assert keys == ["run_t:stp_fixed:x.write_b"] * 3
    audit = await audit_log("agent_run", "run_t")
    assert audit[0].action == "agent.tool_called" and audit[0].agency_id == "agy_mns"

    async def down(ctx: ToolContext, data: Echo) -> ToolOutput[Echo]:
        raise ProblemError("upstream_unavailable")

    gave_up = await call("x.write_b", {"x.write_b": fake("x.write_b", "write", down)}, stage="execute")
    assert gave_up.attempts == 3 and gave_up.result.error.code == "upstream_unavailable"


async def test_timeouts_count_as_unavailable_and_bad_input_is_refused() -> None:
    calls = 0

    async def slow(_: ToolContext, data: Echo) -> ToolOutput[Echo]:
        nonlocal calls
        calls += 1
        await asyncio.sleep(1)
        return ToolOutput(data, "late")

    tools = {"x.read_a": fake("x.read_a", "read", slow, timeout_s=0.01)}
    late = await call("x.read_a", tools)
    assert late.result.error.code == "upstream_unavailable" and calls == 3

    bad = await call("x.read_a", tools, arguments={"wrong": 1})
    assert bad.result.error.code == "validation_failed" and calls == 3


async def test_handler_without_guarded_still_returns_an_error_result() -> None:
    async def raw(ctx: ToolContext, data: Echo) -> ToolResult[Any]:
        raise ProblemError("conflict", detail="already done")

    spec = fake("x.read_a", "read", echo).model_copy(update={"handler": raw})
    result = await call("x.read_a", {"x.read_a": spec})
    assert result.result.error.code == "conflict" and result.step.summary == "already done"


def test_registry_is_cached() -> None:
    assert registry.registry() is registry.registry()
