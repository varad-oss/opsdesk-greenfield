"""Comprehensive tests for the durable thin-slice orchestrator, guardrails, stand-in ledger, and RLS."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.agent import api as agent_api
from opsdesk.agent import registry
from opsdesk.agent.casefile import CaseFile, PrincipalSnapshot
from opsdesk.agent.events import STREAM
from opsdesk.agent.models import SessionRow
from opsdesk.agent.nodes import NodeHooks
from opsdesk.agent.nodes import execute as execute_node
from opsdesk.agent.nodes.reason import enforce_requested_cancellation_first
from opsdesk.agent.runtime import AgentRuntime, get_runtime, set_runtime
from opsdesk.agent.schemas import CaseIssue, LedgerQuote, LedgerQuoteBreakdown, ResolutionOption
from opsdesk.agent.standins import BookingSnapshot, PolicyTierSnapshot, standin_store, tools_for_runtime
from opsdesk.agent.testing import store
from opsdesk.core import db, tenancy
from opsdesk.core.errors import ProblemError
from opsdesk.core.money import Money
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers
from opsdesk.core.time import frozen, now


def _h(user: str, key: str | None = None) -> dict[str, str]:
    headers = auth_headers(DEMO_PRINCIPALS[user])
    if key:
        headers["Idempotency-Key"] = key
    return headers


def _sse_events(body: str) -> list[dict[str, Any]]:
    out = []
    for block in body.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "event" in fields:
            out.append(fields)
    return out


@pytest.fixture(autouse=True)
async def fresh_runtime(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    store.cache_clear()
    standin_store.cache_clear()
    get_runtime().clear_stream_logs()
    monkeypatch.setattr(agent_api, "STREAM_DELAY_S", 0)
    yield
    await get_runtime().close()
    store.cache_clear()
    standin_store.cache_clear()


# 1. Thin slice, end to end through the API


async def test_thin_slice_end_to_end_cancellation(api: httpx.AsyncClient) -> None:
    created = await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))
    assert created.status_code == 201
    sid = created.json()["id"]

    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230 for the Raos, flight cancelled"},
        headers=_h("priya_mns", "e2e-1"),
    )
    assert sent.status_code == 202
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert len(view["issues"]) == 1
    assert view["issues"][0]["intent_code"] == "cancellation"
    assert view["issues"][0]["explicit_request"] == "cancel_booking"

    options = sorted(view["options"], key=lambda o: o["rank"])
    assert len(options) == 3
    assert options[0]["kind"] == "cancel"
    assert options[0]["is_requested_action"] is True
    assert options[0]["is_retention_offer"] is False
    assert options[0]["charge"] == {"amount_minor": 1_840_000, "currency": "INR"}
    assert [o["kind"] for o in options] == ["cancel", "waiver_then_cancel", "amend_dates"]
    assert options[1]["recommended"] is True
    assert options[1]["charge"] == {"amount_minor": 0, "currency": "INR"}
    assert options[2]["is_retention_offer"] is True

    assert len(view["consent_requests"]) == 1
    cr = view["consent_requests"][0]
    assert cr["state"] == "pending"
    assert cr["quote_hash"] == view["operations"][0]["quote"]["quote_hash"]

    run_detail = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()
    assert run_detail["run"]["status"] == "waiting_user"

    # Approve with the exact quote hash.
    approved = await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr["id"], "quote_hash": cr["quote_hash"], "decision": "approved"},
        headers=_h("priya_mns", "e2e-consent"),
    )
    assert approved.status_code == 200 and approved.json()["state"] == "approved"
    await get_runtime().wait_idle(sid)

    final_view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert final_view["operations"][0]["state"] == "verified"
    assert standin_store().bookings["TBOH-418230"].status == "cancelled"
    assert "cancelled" in final_view["messages"][-1]["content"].lower()

    final_run = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()
    assert final_run["run"]["status"] == "completed"

    # Validate full SSE stream.
    stream_resp = await api.get(f"/assist/sessions/{sid}/stream", headers=_h("priya_mns"))
    events = _sse_events(stream_resp.text)
    names = [e["event"] for e in events]
    assert names[0] == "run.started"
    assert "consent.requested" in names
    assert "run.waiting" in names
    assert "operation.updated" in names
    assert names[-1] == "run.completed"
    assert names.index("run.waiting") < names.index("run.completed")
    # Resuming after consent must not replay the consent prompt.
    assert names.count("consent.requested") == 1
    assert names.count("run.waiting") == 1
    assistant = [m for m in final_view["messages"] if m["role"] == "assistant"]
    assert len(assistant) == 2
    for e in events:
        STREAM.validate_json(f'{{"event": "{e["event"]}", "data": {e["data"]}}}')


# 2. Resume after restart (new AgentRuntime over the same Postgres checkpointer)


async def test_resume_after_runtime_restart(api: httpx.AsyncClient) -> None:
    created = await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))
    sid = created.json()["id"]

    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "restart-1"),
    )
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    view_before = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    cr = view_before["consent_requests"][0]
    op_id = view_before["operations"][0]["id"]

    # Simulate process restart: close runtime and replace with a brand-new AgentRuntime instance.
    await get_runtime().close()
    fresh = AgentRuntime()
    set_runtime(fresh)

    approved = await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr["id"], "quote_hash": cr["quote_hash"], "decision": "approved"},
        headers=_h("priya_mns", "restart-consent"),
    )
    assert approved.status_code == 200
    await get_runtime().wait_idle(sid)

    view_after = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view_after["operations"][0]["state"] == "verified"
    assert standin_store().execution_counts.get(op_id) == 1

    final_run = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()
    assert final_run["run"]["status"] == "completed"


# 3. Decline


async def test_decline_withdraws_and_completes(api: httpx.AsyncClient) -> None:
    created = await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))
    sid = created.json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Cancel TBOH-418230 please"},
        headers=_h("priya_mns", "dec-1"),
    )
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    cr = view["consent_requests"][0]
    op_id = view["operations"][0]["id"]

    declined = await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr["id"], "quote_hash": cr["quote_hash"], "decision": "declined"},
        headers=_h("priya_mns", "dec-2"),
    )
    assert declined.status_code == 200 and declined.json()["state"] == "declined"
    await get_runtime().wait_idle(sid)

    final_view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert final_view["operations"][0]["state"] == "withdrawn"
    assert standin_store().execution_counts.get(op_id, 0) == 0
    assert standin_store().bookings["TBOH-418230"].status == "confirmed"
    assert "no changes were made" in final_view["messages"][-1]["content"].lower()
    final_run = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()
    assert final_run["run"]["status"] == "completed"


# 4. Stale hash


async def test_stale_quote_hash_rejected_without_execution(api: httpx.AsyncClient) -> None:
    created = await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))
    sid = created.json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Cancel TBOH-418230"},
        headers=_h("priya_mns", "stale-1"),
    )
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    cr = view["consent_requests"][0]
    op_id = view["operations"][0]["id"]

    resp = await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr["id"], "quote_hash": "f" * 64, "decision": "approved"},
        headers=_h("priya_mns", "stale-2"),
    )
    assert resp.status_code == 409 and resp.json()["code"] == "consent_mismatch"
    assert standin_store().execution_counts.get(op_id, 0) == 0


# 5. Idempotency: re-running execute node creates exactly one execution


async def test_execute_node_rerun_is_idempotent(api: httpx.AsyncClient) -> None:
    created = await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))
    sid = created.json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Cancel TBOH-418230"},
        headers=_h("priya_mns", "idem-1"),
    )
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    cr = view["consent_requests"][0]
    op_id = view["operations"][0]["id"]
    op = standin_store().operations[op_id]

    issue = CaseIssue.model_validate(view["issues"][0])
    state = CaseFile(
        session_id=sid,
        run_id=run_id,
        principal=PrincipalSnapshot.from_principal(DEMO_PRINCIPALS["priya_mns"]),
        issues=[issue],
        actionable_issue_id=issue.id,
        operations=[op],
        consent_decision={
            "decision": "approved",
            "consent_request_id": cr["id"],
            "quote_hash": cr["quote_hash"],
        },
    )
    hooks = NodeHooks(emit=lambda _sid, _ev: None, interrupt=lambda _p: None)

    await execute_node.run(state, hooks)
    await execute_node.run(state, hooks)

    assert standin_store().execution_counts.get(op_id) == 1
    assert standin_store().operations[op_id].attempts == 1


# 6. Isolation (agent + Postgres RLS)


async def test_cross_agency_isolation_and_rls(api: httpx.AsyncClient, session: AsyncSession) -> None:
    # Arjun (agy_bnr) tries to cancel agy_mns booking TBOH-418230.
    created = await api.post("/assist/sessions", json={}, headers=_h("arjun_bnr"))
    arjun_sid = created.json()["id"]
    sent = await api.post(
        f"/assist/sessions/{arjun_sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("arjun_bnr", "iso-1"),
    )
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(arjun_sid)

    view = (await api.get(f"/assist/sessions/{arjun_sid}", headers=_h("arjun_bnr"))).json()
    assert view["operations"] == []
    assert view["options"] == []
    assert view["handoffs"]
    reply_text = " ".join(m["content"].lower() for m in view["messages"] if m["role"] == "assistant")
    assert "rao" not in reply_text
    assert "azure creek" not in reply_text
    assert "not found" in reply_text

    run_detail = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()
    assert run_detail["run"]["status"] == "handed_off"

    # RLS check: create a session for agy_mns, then verify agy_bnr DB session cannot see it.
    priya_created = await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))
    priya_sid = priya_created.json()["id"]

    with tenancy.use(DEMO_PRINCIPALS["arjun_bnr"]):
        await db.apply_tenant_settings(session)
        rows = (await session.execute(select(SessionRow).where(SessionRow.id == priya_sid))).scalars().all()
        assert rows == []


# 7. Ambiguity: two bookings match a name -> one question -> answer resolves it


async def test_ambiguity_disambiguation_flow(api: httpx.AsyncClient) -> None:
    base = now()
    standin_store().add_booking(
        BookingSnapshot(
            ref="TBOH-419999",
            agency_id="agy_mns",
            travellers=["Anil Rao", "Meera Rao"],
            hotel="Desert Pearl Resort",
            city="Abu Dhabi",
            supplier_id="sup_azure_creek",
            nights=2,
            paid=Money(amount_minor=3_000_000),
            check_in=base + timedelta(days=10),
            status="confirmed",
            item_ids=["bki_419999_1"],
            policy=[
                PolicyTierSnapshot(label="free", from_hours_before=72, charge=Money.zero()),
                PolicyTierSnapshot(label="100%", from_hours_before=0, charge=Money(amount_minor=3_000_000)),
            ],
        )
    )

    created = await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))
    sid = created.json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel the hotel booking for Anil Rao"},
        headers=_h("priya_mns", "amb-1"),
    )
    await get_runtime().wait_idle(sid)

    mid_view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assistant_msgs = [m["content"] for m in mid_view["messages"] if m["role"] == "assistant"]
    assert len(assistant_msgs) == 1
    assert "TBOH-418230" in assistant_msgs[0] and "TBOH-419999" in assistant_msgs[0]
    assert mid_view["consent_requests"] == []

    # Answer selecting the second booking.
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "TBOH-419999 please"},
        headers=_h("priya_mns", "amb-2"),
    )
    await get_runtime().wait_idle(sid)

    after_view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert len(after_view["consent_requests"]) == 1
    assert after_view["operations"][0]["booking_ref"] == "TBOH-419999"
    assert after_view["options"][0]["charge"] == {"amount_minor": 0, "currency": "INR"}


# 8. One active run per session: message sent mid-run is handled sequentially, not dropped


async def test_one_active_run_per_session_queues_second_message(api: httpx.AsyncClient) -> None:
    created = await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))
    sid = created.json()["id"]

    # Send two messages back-to-back without awaiting wait_idle between them so the second arrives mid-run.
    r1 = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Where is the Kapoor refund?"},
        headers=_h("priya_mns", "q-1"),
    )
    r2 = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "q-2"),
    )
    assert r1.status_code == 202 and r2.status_code == 202
    assert r1.json()["run_id"] != r2.json()["run_id"]

    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    user_msgs = [m["content"] for m in view["messages"] if m["role"] == "user"]
    assert len(user_msgs) == 2
    assert len(view["handoffs"]) >= 1
    assert len(view["consent_requests"]) == 1


# 9. Guardrail unit test + Stand-in ledger §13 unit tests


def test_guardrail_requested_cancellation_first() -> None:
    issue = CaseIssue(
        id="iss_1",
        session_id="ses_1",
        ordinal=1,
        summary="Cancel booking",
        intent_code="cancellation",
        explicit_request="cancel_booking",
        status="investigating",
    )
    quote = LedgerQuote(
        id="qte_1",
        operation_type="cancel_booking",
        booking_ref="TBOH-418230",
        item_ids=["bki_1"],
        breakdown=LedgerQuoteBreakdown(
            charge=Money(amount_minor=1_840_000),
            refund=Money(amount_minor=3_680_000),
            fees=Money.zero(),
        ),
        policy_version="pol_v1",
        policy_tier_label="1 night",
        valid_until=now() + timedelta(minutes=30),
        quote_hash="a" * 64,
        created_at=now(),
    )
    retention = ResolutionOption(
        id="rop_ret",
        issue_id="iss_1",
        kind="amend_dates",
        title="Move dates",
        explanation="Keep booking",
        charge=Money.zero(),
        is_requested_action=False,
        is_retention_offer=True,
        recommended=True,
        rank=1,
    )
    cancel = ResolutionOption(
        id="rop_cxl",
        issue_id="iss_1",
        kind="cancel",
        title="Cancel booking",
        explanation="Cancel now",
        quote_id="qte_1",
        charge=Money(amount_minor=1_840_000),
        is_requested_action=True,
        is_retention_offer=False,
        recommended=False,
        rank=2,
    )

    ordered = enforce_requested_cancellation_first(issue, [retention, cancel], quote=quote)
    assert ordered[0].id == "rop_cxl" and ordered[0].rank == 1
    assert ordered[1].id == "rop_ret" and ordered[1].rank == 2

    # Missing requested cancellation -> policy_violation.
    with pytest.raises(ProblemError) as missing_err:
        enforce_requested_cancellation_first(issue, [retention], quote=quote)
    assert missing_err.value.code == "policy_violation"

    # Wrong charge vs quote -> policy_violation.
    wrong_charge = cancel.model_copy(update={"charge": Money.zero()})
    with pytest.raises(ProblemError) as charge_err:
        enforce_requested_cancellation_first(issue, [wrong_charge], quote=quote)
    assert charge_err.value.code == "policy_violation"


async def test_standin_ledger_enforces_section_13_rules() -> None:
    priya = DEMO_PRINCIPALS["priya_mns"]
    arjun = DEMO_PRINCIPALS["arjun_bnr"]
    tools = tools_for_runtime()
    t0 = now()

    with frozen(t0):
        # 1. Cross-agency get_booking -> not_found.
        denied = await registry.execute(
            "travel.get_booking",
            {"booking_ref": "TBOH-418230"},
            principal=arjun,
            stage="resolve_context",
            run_id="run_s13",
            tools=tools,
        )
        assert not denied.result.ok and denied.result.error and denied.result.error.code == "not_found"

        # 2. Quote operation.
        quoted = await registry.execute(
            "transactions.quote_operation",
            {"operation_type": "cancel_booking", "booking_ref": "TBOH-418230"},
            principal=priya,
            stage="reason",
            run_id="run_s13",
            step_id="stp_q1",
            tools=tools,
        )
        assert quoted.result.ok and quoted.result.data is not None
        op = quoted.result.data.operation
        qhash = quoted.result.data.quote.quote_hash

        # 3. Execute without consent -> consent_required.
        no_consent = await registry.execute(
            "transactions.execute_operation",
            {"operation_id": op.id, "quote_hash": qhash},
            principal=priya,
            stage="execute",
            run_id="run_s13",
            step_id="stp_e_no_consent",
            tools=tools,
        )
        assert (
            not no_consent.result.ok and no_consent.result.error and no_consent.result.error.code == "consent_required"
        )

        # 4. Record consent with wrong hash -> consent_mismatch.
        bad_hash = await registry.execute(
            "transactions.record_consent",
            {"operation_id": op.id, "consent_request_id": "crq_1", "quote_hash": "0" * 64, "decision": "approved"},
            principal=priya,
            stage="execute",
            run_id="run_s13",
            step_id="stp_c_bad",
            tools=tools,
        )
        assert not bad_hash.result.ok and bad_hash.result.error and bad_hash.result.error.code == "consent_mismatch"

        # 5. Record valid consent -> consented.
        ok_consent = await registry.execute(
            "transactions.record_consent",
            {"operation_id": op.id, "consent_request_id": "crq_1", "quote_hash": qhash, "decision": "approved"},
            principal=priya,
            stage="execute",
            run_id="run_s13",
            step_id="stp_c_ok",
            tools=tools,
        )
        assert ok_consent.result.ok and ok_consent.result.data.state == "consented"

    # 6. Expired quote -> quote_expired on execute.
    with frozen(t0 + timedelta(hours=2)):
        expired = await registry.execute(
            "transactions.execute_operation",
            {"operation_id": op.id, "quote_hash": qhash},
            principal=priya,
            stage="execute",
            run_id="run_s13",
            step_id="stp_e_exp",
            tools=tools,
        )
        assert not expired.result.ok and expired.result.error and expired.result.error.code == "quote_expired"

    # 7. Execute within validity window + idempotent replay + verify.
    with frozen(t0 + timedelta(minutes=5)):
        ex1 = await registry.execute(
            "transactions.execute_operation",
            {"operation_id": op.id, "quote_hash": qhash},
            principal=priya,
            stage="execute",
            run_id="run_s13",
            step_id="stp_e_real",
            tools=tools,
        )
        ex2 = await registry.execute(
            "transactions.execute_operation",
            {"operation_id": op.id, "quote_hash": qhash},
            principal=priya,
            stage="execute",
            run_id="run_s13",
            step_id="stp_e_real",
            tools=tools,
        )
        assert ex1.result.ok and ex1.result.data.state == "confirmed"
        assert ex2.result.ok and ex2.result.data.id == ex1.result.data.id
        assert standin_store().execution_counts[op.id] == 1

        ver = await registry.execute(
            "transactions.verify_operation",
            {"operation_id": op.id},
            principal=priya,
            stage="verify",
            run_id="run_s13",
            step_id="stp_v_real",
            tools=tools,
        )
        assert ver.result.ok and ver.result.data.state == "verified"
        assert standin_store().bookings["TBOH-418230"].status == "cancelled"


async def test_second_request_in_same_session_gets_its_own_consent(api: httpx.AsyncClient) -> None:
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "two-1"),
    )
    await get_runtime().wait_idle(sid)
    cr = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()["consent_requests"][0]
    await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr["id"], "quote_hash": cr["quote_hash"], "decision": "declined"},
        headers=_h("priya_mns", "two-c1"),
    )
    await get_runtime().wait_idle(sid)

    second = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-415907"},
        headers=_h("priya_mns", "two-2"),
    )
    await get_runtime().wait_idle(sid)
    run = (await api.get(f"/agent/runs/{second.json()['run_id']}", headers=_h("vikram"))).json()["run"]
    assert run["status"] == "waiting_user"
    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    pending = [c for c in view["consent_requests"] if c["state"] == "pending"]
    assert len(pending) == 1 and pending[0]["id"] != cr["id"]


async def test_stream_opened_before_the_run_receives_its_events(api: httpx.AsyncClient) -> None:
    # The browser opens the stream on page load, before the first message; it must stay open for the run.
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    seen: list[str] = []

    async def listen() -> None:
        async for item in get_runtime().stream_session_events(sid, follow=True, heartbeat_s=0.05):
            if item is not None:
                seen.append(item[1].event)
                if item[1].event == "run.waiting":
                    return

    listener = asyncio.create_task(listen())
    await asyncio.sleep(0.2)  # idle: heartbeats only, the stream must not end
    assert not listener.done()
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "follow-1"),
    )
    await asyncio.wait_for(listener, timeout=10)
    assert seen[0] == "run.started" and "consent.requested" in seen
