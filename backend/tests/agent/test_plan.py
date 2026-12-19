"""Tests for playbooks, plan stage, richer context resolution, refund/reconfirmation outcomes, and isolation."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest
from pydantic import ValidationError

from opsdesk.agent import api as agent_api
from opsdesk.agent import playbooks
from opsdesk.agent.casefile import CaseFile, IssueContext, PrincipalSnapshot
from opsdesk.agent.evals.metrics import score
from opsdesk.agent.evals.runner import play
from opsdesk.agent.evals.scenario import load_all
from opsdesk.agent.evals.world import StandinWorld
from opsdesk.agent.fixtures.__main__ import PLAN_ADAPT_JSON_PATH, render_plan_adapt_fixtures
from opsdesk.agent.nodes import NodeHooks, plan, resolve_context
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.schemas import CaseIssue, IssueEntities
from opsdesk.agent.standins import standin_store
from opsdesk.agent.testing import store
from opsdesk.ai.public import clear_failed_purposes, fail_purposes
from opsdesk.cases import demo_tickets
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers

FLAGSHIP_MSG = (
    "Hi, Mr & Mrs Rao were flying BOM-DXB on SkyIndus SI 421 but the airline cancelled it because of the airspace "
    "closure, notice attached. Please cancel their Dubai hotel without charges. Also the Kapoor refund for Phuket "
    "still hasn't come, it's been 9 days. And can you check the Singapore booking for Ms Iyer next month is "
    "reconfirmed?"
)


def _h(user: str, key: str | None = None) -> dict[str, str]:
    headers = auth_headers(DEMO_PRINCIPALS[user])
    if key:
        headers["Idempotency-Key"] = key
    return headers


@pytest.fixture(autouse=True)
async def _clean_state(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    clear_failed_purposes()
    store.cache_clear()
    standin_store.cache_clear()
    get_runtime().clear_stream_logs()
    monkeypatch.setattr(agent_api, "STREAM_DELAY_S", 0)
    yield
    clear_failed_purposes()
    await get_runtime().close()
    store.cache_clear()
    standin_store.cache_clear()


# ---------------------------------------------------------------- 1. Playbook loading & validation


def test_all_playbooks_load_and_validate() -> None:
    loaded = playbooks.load_playbooks()
    expected_ids = {
        "cancellation",
        "cancellation_waiver",
        "refund_status",
        "reconfirmation",
        "amendment_dates",
        "special_assistance",
    }
    assert expected_ids <= set(loaded.keys())
    for pb in loaded.values():
        assert pb.version == "1.0.0"
        assert pb.intents


def test_playbook_rejects_unknown_tool() -> None:
    bad_yaml = """
id: bogus
version: "1.0.0"
intents: [other]
steps:
  - id: bad_step
    tool: travel.does_not_exist
    args: {}
    optional: false
    depends_on: []
"""
    with pytest.raises(ValueError, match="unknown tool"):
        playbooks.load_playbook_from_yaml(bad_yaml)


def test_playbook_rejects_dependency_cycle() -> None:
    cyclic_yaml = """
id: cyclic
version: "1.0.0"
intents: [other]
steps:
  - id: step_a
    tool: travel.get_booking
    args: {booking_ref: "{booking_ref}"}
    optional: false
    depends_on: [step_b]
  - id: step_b
    tool: travel.get_payments
    args: {booking_ref: "{booking_ref}"}
    optional: true
    depends_on: [step_a]
"""
    with pytest.raises((ValueError, ValidationError), match="cycle"):
        playbooks.load_playbook_from_yaml(cyclic_yaml)


# ---------------------------------------------------------------- 2. Planner unit tests


def _make_flagship_casefile() -> CaseFile:
    principal = DEMO_PRINCIPALS["priya_mns"]
    bookings = standin_store().bookings
    return CaseFile(
        session_id="ses_plan_unit",
        run_id="run_plan_unit",
        principal=PrincipalSnapshot.from_principal(principal),
        issues=[
            CaseIssue(
                id="iss_1",
                session_id="ses_plan_unit",
                ordinal=1,
                summary="Cancel Rao Dubai hotel",
                intent_code="cancellation",
                explicit_request="cancel_booking",
                entities=IssueEntities(booking_refs=["TBOH-418230"]),
                status="investigating",
            ),
            CaseIssue(
                id="iss_2",
                session_id="ses_plan_unit",
                ordinal=2,
                summary="Check Kapoor Phuket refund",
                intent_code="refund_status",
                explicit_request="refund_chase",
                entities=IssueEntities(booking_refs=["TBOH-415907"]),
                status="investigating",
            ),
            CaseIssue(
                id="iss_3",
                session_id="ses_plan_unit",
                ordinal=3,
                summary="Reconfirm Iyer Singapore booking",
                intent_code="reconfirmation",
                explicit_request="information",
                entities=IssueEntities(booking_refs=["TBOH-421664"]),
                status="investigating",
            ),
        ],
        bookings={
            "TBOH-418230": bookings["TBOH-418230"],
            "TBOH-415907": bookings["TBOH-415907"],
            "TBOH-421664": bookings["TBOH-421664"],
        },
        booking_ref_by_issue={
            "iss_1": "TBOH-418230",
            "iss_2": "TBOH-415907",
            "iss_3": "TBOH-421664",
        },
        actionable_issue_id="iss_1",
        context={
            "iss_2": IssueContext(
                side_conversations=[{"id": "sc_415907_1", "status": "awaiting_supplier"}],
            )
        },
    )


async def test_planner_instantiates_f1_playbooks_and_records_skip_with_reason(
    api: httpx.AsyncClient,
) -> None:
    del api  # ensures DB migrations / session setup
    state = _make_flagship_casefile()
    hooks = NodeHooks(emit=lambda _sid, _ev: None, interrupt=lambda payload: payload)

    out = await plan.run(state, hooks)
    assert out.route == "continue"
    assert out.plan_versions == {
        "iss_1": "cancellation@1.0.0",
        "iss_2": "refund_status@1.0.0",
        "iss_3": "reconfirmation@1.0.0",
    }

    # plan.adapt fixture skips optional `list_side_conversations` on issue 2 with a recorded reason.
    skipped = [s for s in out.plan if s.issue_id == "iss_2" and s.step_key == "list_side_conversations"]
    assert len(skipped) == 1
    assert skipped[0].status == "skipped"
    assert skipped[0].reason and "context resolution" in skipped[0].reason.lower()

    llm_steps = [s for s in out.steps if s.stage == "plan" and s.kind == "llm"]
    assert len(llm_steps) == 1
    assert llm_steps[0].name == "plan.adapt" and llm_steps[0].status == "ok"

    plan_steps = [s for s in out.steps if s.stage == "plan" and s.kind == "decision"]
    assert len(plan_steps) == 3
    assert "cancellation@1.0.0" in plan_steps[0].summary
    assert "refund_status@1.0.0" in plan_steps[1].summary
    assert "skip list_side_conversations" in plan_steps[1].summary
    assert "reconfirmation@1.0.0" in plan_steps[2].summary


async def test_planner_keeps_instantiated_plan_when_plan_adapt_fails(
    api: httpx.AsyncClient,
) -> None:
    del api
    fail_purposes(["plan.adapt"])
    state = _make_flagship_casefile()
    hooks = NodeHooks(emit=lambda _sid, _ev: None, interrupt=lambda payload: payload)

    out = await plan.run(state, hooks)
    assert out.route == "continue"
    assert out.plan_versions == {
        "iss_1": "cancellation@1.0.0",
        "iss_2": "refund_status@1.0.0",
        "iss_3": "reconfirmation@1.0.0",
    }
    # All instantiated steps stay pending (none skipped) and fallback is noted in trace.
    assert all(s.status == "pending" for s in out.plan)
    llm_steps = [s for s in out.steps if s.stage == "plan" and s.kind == "llm"]
    assert len(llm_steps) == 1 and llm_steps[0].status == "error"
    plan_steps = [s for s in out.steps if s.stage == "plan" and s.kind == "decision"]
    assert all("plan.adapt unavailable" in s.summary for s in plan_steps)


def test_planner_ignores_invalid_adaptations_on_required_or_unknown_steps() -> None:
    state = _make_flagship_casefile()
    pb = playbooks.playbook_for_intent("refund_status")
    assert pb is not None
    steps = plan.instantiate_playbook(state.issues[1], pb, "TBOH-415907")
    state.plan = list(steps)

    bad_output = plan.PlanAdaptOutput(
        adaptations=[
            plan.PlanAdaptationItem(
                issue_ordinal=2,
                action="skip",
                step_key="get_refunds",
                reason="Try skipping a required step",
            ),
            plan.PlanAdaptationItem(
                issue_ordinal=2,
                action="add",
                step_key="invented_step",
                reason="Try adding an unknown step",
            ),
        ]
    )
    plan._apply_adaptations(state, [(state.issues[1], pb, steps)], bad_output)
    assert all(s.status == "pending" for s in state.plan)
    assert len(state.plan_adaptations) == 2
    assert all(a.action == "ignored" for a in state.plan_adaptations)


def test_scripted_plan_adapt_fixtures_are_up_to_date() -> None:
    expected = render_plan_adapt_fixtures()
    actual = PLAN_ADAPT_JSON_PATH.read_text(encoding="utf-8")
    assert actual == expected, (
        "Run `cd backend && uv run python -m opsdesk.agent.fixtures` to regenerate plan_adapt.json"
    )


# ---------------------------------------------------------------- 3. Flagship F1 through HTTP API


async def test_f1_api_reconfirmation_refund_and_cancellation_with_playbook_trace(
    api: httpx.AsyncClient,
) -> None:
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": FLAGSHIP_MSG},
        headers=_h("priya_mns", "plan-f1-1"),
    )
    assert sent.status_code == 202
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    # Zero clarifying questions: only 1 user message + 1 assistant reply before consent.
    assistant_msgs = [m for m in view["messages"] if m["role"] == "assistant"]
    assert len(assistant_msgs) == 1
    reply = assistant_msgs[0]["content"]
    assert "?" not in reply

    # Reconfirmation resolved with HL-55102 (no hand-off).
    assert "HL-55102" in reply
    assert view["issues"][2]["status"] == "resolved"

    # Refund says RF-77120, ₹42,750, 9 days and is handed off with a brief whose ticket exists.
    assert "RF-77120" in reply
    assert "₹42,750" in reply
    assert "9 days" in reply
    assert len(view["handoffs"]) == 1
    brief = view["handoffs"][0]
    assert brief["bookings"] == ["TBOH-415907"]
    assert "playbook:refund_status@1.0.0" in brief["policies"]
    assert "refund.sla.days=7" in brief["policies"]
    assert len(brief["calculations"]) >= 2
    ticket_resp = await api.get(f"/tickets/{brief['ticket_id']}", headers=_h("priya_mns"))
    assert ticket_resp.status_code == 200

    # Cancellation reaches consent with ₹18,400.
    assert "₹18,400" in reply
    assert len(view["consent_requests"]) == 1
    cr = view["consent_requests"][0]
    assert cr["charge"]["amount_minor"] == 1_840_000

    # Trace contains playbook versions for all three issues.
    detail = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()
    plan_summaries = [s["summary"] for s in detail["steps"] if s["stage"] == "plan"]
    assert any("cancellation@1.0.0" in s for s in plan_summaries)
    assert any("refund_status@1.0.0" in s for s in plan_summaries)
    assert any("reconfirmation@1.0.0" in s for s in plan_summaries)


# ---------------------------------------------------------------- 4. Context: prior tickets OD-10988 & OD-10941


async def test_context_resolver_loads_prior_tickets_without_asking(api: httpx.AsyncClient) -> None:
    del api
    await demo_tickets.load()

    principal = DEMO_PRINCIPALS["priya_mns"]
    state = CaseFile(
        session_id="ses_ctx_tickets",
        run_id="run_ctx_tickets",
        principal=PrincipalSnapshot.from_principal(principal),
        issues=[
            CaseIssue(
                id="iss_kapoor",
                session_id="ses_ctx_tickets",
                ordinal=1,
                summary="Check Kapoor Phuket refund",
                intent_code="refund_status",
                explicit_request="refund_chase",
                entities=IssueEntities(traveller_names=["Kapoor"]),
                status="open",
            )
        ],
        cities_by_issue={"iss_kapoor": ["Phuket"]},
    )
    hooks = NodeHooks(emit=lambda _sid, _ev: None, interrupt=lambda payload: payload)

    out = await resolve_context.run(state, hooks)
    assert out.route == "continue"
    assert out.open_questions == []
    assert out.booking_ref_by_issue["iss_kapoor"] == "TBOH-415907"

    ctx = out.context["iss_kapoor"]
    ticket_numbers = {t.get("ticket_number") for t in ctx.prior_tickets}
    assert {"OD-10988", "OD-10941"} <= ticket_numbers
    assert len(ctx.side_conversations) >= 1


# ---------------------------------------------------------------- 5. Isolation: agy_bnr asking about Kapoor refund


async def test_bnr_asking_about_kapoor_refund_sees_nothing_of_monsoon_trails(
    api: httpx.AsyncClient,
) -> None:
    sid = (await api.post("/assist/sessions", json={}, headers=_h("arjun_bnr"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Where is our Kapoor refund RF-77120?"},
        headers=_h("arjun_bnr", "iso-kapoor-1"),
    )
    assert sent.status_code == 202
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("arjun_bnr"))).json()
    assert view["operations"] == []
    all_text = " ".join(m["content"] for m in view["messages"] if m["role"] == "assistant")
    assert "TBOH-415907" not in all_text
    assert "RF-77120" not in all_text
    assert "42,750" not in all_text
    assert "OD-10988" not in all_text
    assert "Lotus Bay" not in all_text


# ---------------------------------------------------------------- 6. Eval scenarios


@pytest.mark.parametrize("scenario_id", ["SI_RECONFIRM", "SI_REFUND_WITHIN_SLA", "MI_CANCEL_AND_RECONFIRM"])
async def test_eval_scenarios_pass_with_zero_hard_violations(
    api: httpx.AsyncClient,
    scenario_id: str,
) -> None:
    scenarios = {s.id: s for s in load_all()}
    scenario = scenarios[scenario_id]
    world = StandinWorld()
    rec = await play(scenario, api, world=world)
    result = score(scenario, rec)
    assert result.violations == [], f"{scenario_id} hard violations: {result.violations}"
    assert result.passed, f"{scenario_id} failed checks: {result.failures}"


async def test_settled_refund_older_than_sla_is_resolved_not_handed_off(api: httpx.AsyncClient) -> None:
    store_ref = standin_store()
    rf = store_ref.refunds["RF-77120"]
    store_ref.refunds["RF-77120"] = rf.model_copy(update={"status": "settled", "age_days": 10})

    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Where is our Kapoor refund RF-77120?"},
        headers=_h("priya_mns", "settled-rf-1"),
    )
    assert sent.status_code == 202
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view["handoffs"] == []
    assert view["issues"][0]["status"] == "resolved"
    reply = view["messages"][-1]["content"]
    assert "RF-77120" in reply and "settled" in reply.lower()
