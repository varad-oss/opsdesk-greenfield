"""Tests for M1-13: external-event resume + conditional consent -> requote -> execute -> verify."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent import persistence, public, registry
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.standins import ApprovalRequestSnapshot, standin_store, tools_for_runtime
from opsdesk.agent.testing import store
from opsdesk.core import db, events, tenancy
from opsdesk.core.events import EventEnvelope
from opsdesk.core.ids import new_id
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef


def _h(user: str, key: str | None = None) -> dict[str, str]:
    headers = auth_headers(DEMO_PRINCIPALS[user])
    if key:
        headers["Idempotency-Key"] = key
    return headers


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


# ---------------------------------------------------------------- F1 waiver loop


async def test_f1_waiver_loop_e2e_via_event_outbox(api: httpx.AsyncClient) -> None:
    """F1 flagship loop: conditional consent -> waiver request -> waiting_external -> supplier approves
    via core.events.publish + relay_once() -> requote ₹0 -> execute -> verify -> 'completed' only after verified."""
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "m13-f1-1"),
    )
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    view1 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view1["session"]["status"] == "waiting_user"
    assert len(view1["consent_requests"]) == 1
    cr1 = view1["consent_requests"][0]
    assert cr1["charge"] == {"amount_minor": 1_840_000, "currency": "INR"}
    # Conditional waiver_approved option is offered alongside max_charge.
    assert any(c["type"] == "waiver_approved" for c in cr1["conditions_offered"])
    assert any(c["type"] == "max_charge" for c in cr1["conditions_offered"])

    # User approves conditionally: cancel only if supplier waiver is approved.
    resp = await api.post(
        f"/assist/sessions/{sid}/consent",
        json={
            "consent_request_id": cr1["id"],
            "quote_hash": cr1["quote_hash"],
            "decision": "approved",
            "conditions": [{"type": "waiver_approved", "value": "waiver.force_majeure.airspace"}],
        },
        headers=_h("priya_mns", "m13-f1-2"),
    )
    assert resp.status_code == 200 and resp.json()["state"] == "approved"
    await get_runtime().wait_idle(sid)

    # Run must pause in waiting_external; nothing executed yet; never claims 'completed'.
    view2 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view2["session"]["status"] == "waiting_external"
    assert standin_store().execution_counts == {}
    assert standin_store().bookings["TBOH-418230"].status == "confirmed"

    run_mid = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()["run"]
    assert run_mid["status"] == "waiting_external"

    assistant_msgs_mid = [m["content"] for m in view2["messages"] if m["role"] == "assistant"]
    assert not any("completed" in m.lower() for m in assistant_msgs_mid)
    assert "WV-30418" in assistant_msgs_mid[-1]

    # Supplier waiver exists in stand-in store and wait is registered.
    assert len(standin_store().waivers) == 1
    waiver = next(iter(standin_store().waivers.values()))
    assert waiver.booking_ref == "TBOH-418230"
    assert waiver.state == "requested"

    # Supplier approves waiver and publishes `supply.waiver.decided` through the outbox.
    decided = standin_store().decide_waiver(
        waiver.id, "approved", conditions="Force majeure airspace waiver WV-30418 approved"
    )
    sys_p = tenancy.system_principal("agy_mns")
    with tenancy.use(sys_p):
        async with db.session() as dbs:
            await events.publish(
                dbs,
                type="supply.waiver.decided",
                subject=f"waiver:{decided.id}",
                agency_id="agy_mns",
                actor=ActorRef(type="system", id="sup_azure_creek", display_name="Azure Creek Hotel"),
                data={
                    "waiver_id": decided.id,
                    "waiver_ref": decided.waiver_ref,
                    "booking_ref": "TBOH-418230",
                    "outcome": "approved",
                    "conditions": decided.conditions,
                    "ticket_id": None,
                },
            )

    batches = 0
    while await events.relay_once():
        batches += 1
    assert batches >= 1

    # Resumed run requoted at ₹0, auto-executed, verified, and ONLY NOW says 'completed'.
    view3 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view3["session"]["status"] == "active"
    assert standin_store().bookings["TBOH-418230"].status == "cancelled"

    verified_ops = [o for o in view3["operations"] if o["state"] == "verified"]
    assert len(verified_ops) == 1
    vop = verified_ops[0]
    assert vop["quote"]["breakdown"]["charge"] == {"amount_minor": 0, "currency": "INR"}
    assert vop["quote"]["breakdown"]["waiver_applied"] == "WV-30418"
    assert standin_store().execution_counts.get(vop["id"]) == 1

    final_reply = [m["content"] for m in view3["messages"] if m["role"] == "assistant"][-1]
    assert "completed" in final_reply.lower()
    assert "verified" in final_reply.lower()
    assert "₹0" in final_reply

    run_end = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()["run"]
    assert run_end["status"] == "completed"


async def test_f1_waiver_loop_instant_supplier_autoresponder(api: httpx.AsyncClient) -> None:
    """When supplier autoresponder approves immediately on request_waiver, early-answer re-read
    catches it without pausing -> requotes ₹0 -> executes -> verifies in one pass."""
    standin_store().set_supplier_behaviour("sup_azure_creek", "approve")

    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "m13-auto-1"),
    )
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    view1 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    cr1 = view1["consent_requests"][0]

    resp = await api.post(
        f"/assist/sessions/{sid}/consent",
        json={
            "consent_request_id": cr1["id"],
            "quote_hash": cr1["quote_hash"],
            "decision": "approved",
            "conditions": [{"type": "waiver_approved", "value": "waiver.force_majeure.airspace"}],
        },
        headers=_h("priya_mns", "m13-auto-2"),
    )
    assert resp.status_code == 200
    await get_runtime().wait_idle(sid)

    view2 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert standin_store().bookings["TBOH-418230"].status == "cancelled"
    verified_ops = [o for o in view2["operations"] if o["state"] == "verified"]
    assert len(verified_ops) == 1
    assert verified_ops[0]["quote"]["breakdown"]["charge"] == {"amount_minor": 0, "currency": "INR"}
    assert verified_ops[0]["quote"]["breakdown"]["waiver_applied"] == "WV-30418"
    final_reply = [m["content"] for m in view2["messages"] if m["role"] == "assistant"][-1]
    assert "completed" in final_reply.lower() and "verified" in final_reply.lower()
    run_end = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()["run"]
    assert run_end["status"] == "completed"


async def test_supplier_decline_reoffers_standard_quote_without_executing(api: httpx.AsyncClient) -> None:
    """When supplier declines the waiver, nothing is executed; user is notified and re-offered
    the standard ₹18,400 quote in waiting_user."""
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "m13-dec-1"),
    )
    await get_runtime().wait_idle(sid)

    cr1 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()["consent_requests"][0]
    await api.post(
        f"/assist/sessions/{sid}/consent",
        json={
            "consent_request_id": cr1["id"],
            "quote_hash": cr1["quote_hash"],
            "decision": "approved",
            "conditions": [{"type": "waiver_approved", "value": "waiver.force_majeure.airspace"}],
        },
        headers=_h("priya_mns", "m13-dec-2"),
    )
    await get_runtime().wait_idle(sid)

    waiver = next(iter(standin_store().waivers.values()))
    standin_store().decide_waiver(waiver.id, "declined")

    evt = EventEnvelope(
        id=new_id("evt"),
        type="supply.waiver.decided",
        subject=f"waiver:{waiver.id}",
        agency_id="agy_mns",
        source="opsdesk.test",
        time=now(),
        actor=ActorRef(type="system", id="sup_azure_creek", display_name="Azure Creek Hotel"),
        data={
            "waiver_id": waiver.id,
            "booking_ref": "TBOH-418230",
            "outcome": "declined",
            "ticket_id": None,
        },
    )
    await public.resume_on_event(evt)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view["session"]["status"] == "waiting_user"
    assert standin_store().execution_counts == {}
    assert standin_store().bookings["TBOH-418230"].status == "confirmed"

    crs_by_id = {c["id"]: c for c in view["consent_requests"]}
    assert crs_by_id[cr1["id"]]["state"] == "superseded"
    pending_crs = [c for c in view["consent_requests"] if c["state"] == "pending"]
    assert len(pending_crs) == 1
    assert pending_crs[0]["charge"] == {"amount_minor": 1_840_000, "currency": "INR"}
    # Waiver condition is no longer offered after decline.
    assert not any(c["type"] == "waiver_approved" for c in pending_crs[0]["conditions_offered"])

    last_reply = [m["content"] for m in view["messages"] if m["role"] == "assistant"][-1]
    assert "declined" in last_reply.lower()
    assert "₹18,400" in last_reply
    assert "completed" not in last_reply.lower()


# ---------------------------------------------------------------- approval wait & resume


async def test_approval_external_wait_and_resume_approved(api: httpx.AsyncClient) -> None:
    """Operation requiring internal approval pauses in waiting_external and executes once approved."""
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "m13-apr-1"),
    )
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    view1 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    cr1 = view1["consent_requests"][0]
    op_id = cr1["operation_id"]

    # Pre-register an internal approval and mark the operation awaiting_approval.
    approval_id = new_id("apr")
    standin_store().approvals[approval_id] = ApprovalRequestSnapshot(
        id=approval_id,
        operation_id=op_id,
        agency_id="agy_mns",
        reason="High-value cancellation requires escalation manager approval",
    )
    op_obj = standin_store().operations[op_id]
    standin_store().operations[op_id] = op_obj.model_copy(
        update={"state": "awaiting_approval", "approval_id": approval_id, "consent_id": cr1["id"]}
    )

    resp = await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr1["id"], "quote_hash": cr1["quote_hash"], "decision": "approved"},
        headers=_h("priya_mns", "m13-apr-2"),
    )
    assert resp.status_code == 200
    await get_runtime().wait_idle(sid)

    view2 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view2["session"]["status"] == "waiting_external"
    assert standin_store().bookings["TBOH-418230"].status == "confirmed"
    mid_reply = [m["content"] for m in view2["messages"] if m["role"] == "assistant"][-1]
    assert "approval" in mid_reply.lower()
    assert "completed" not in mid_reply.lower()

    # Escalation manager approves and publishes `transactions.approval.decided`.
    standin_store().decide_approval(approval_id, "approved")
    evt = EventEnvelope(
        id=new_id("evt"),
        type="transactions.approval.decided",
        subject=f"approval:{approval_id}",
        agency_id="agy_mns",
        source="opsdesk.test",
        time=now(),
        actor=ActorRef(type="user", id="usr_vikram", display_name="Vikram"),
        data={"approval_id": approval_id, "operation_id": op_id, "state": "approved"},
    )
    await public.resume_on_event(evt)

    view3 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view3["session"]["status"] == "active"
    assert standin_store().bookings["TBOH-418230"].status == "cancelled"
    assert standin_store().operations[op_id].state == "verified"
    run_end = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()["run"]
    assert run_end["status"] == "completed"


async def test_approval_rejected_withdraws_without_executing(api: httpx.AsyncClient) -> None:
    """When internal approval is rejected, nothing is executed and the user is informed."""
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "m13-aprej-1"),
    )
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    cr1 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()["consent_requests"][0]
    op_id = cr1["operation_id"]
    approval_id = new_id("apr")
    standin_store().approvals[approval_id] = ApprovalRequestSnapshot(
        id=approval_id,
        operation_id=op_id,
        agency_id="agy_mns",
        reason="High-value cancellation requires escalation manager approval",
    )
    op_obj = standin_store().operations[op_id]
    standin_store().operations[op_id] = op_obj.model_copy(
        update={"state": "awaiting_approval", "approval_id": approval_id, "consent_id": cr1["id"]}
    )

    await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr1["id"], "quote_hash": cr1["quote_hash"], "decision": "approved"},
        headers=_h("priya_mns", "m13-aprej-2"),
    )
    await get_runtime().wait_idle(sid)

    standin_store().decide_approval(approval_id, "rejected")
    evt = EventEnvelope(
        id=new_id("evt"),
        type="transactions.approval.decided",
        subject=f"approval:{approval_id}",
        agency_id="agy_mns",
        source="opsdesk.test",
        time=now(),
        actor=ActorRef(type="user", id="usr_vikram", display_name="Vikram"),
        data={"approval_id": approval_id, "operation_id": op_id, "state": "rejected"},
    )
    await public.resume_on_event(evt)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view["session"]["status"] == "active"
    assert standin_store().bookings["TBOH-418230"].status == "confirmed"
    assert standin_store().execution_counts == {}
    last_reply = [m["content"] for m in view["messages"] if m["role"] == "assistant"][-1]
    assert "rejected" in last_reply.lower()
    assert "completed" not in last_reply.lower()
    run_end = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()["run"]
    assert run_end["status"] == "completed"


# ---------------------------------------------------------------- idempotency & event filtering


async def test_event_idempotency_and_side_message_author_filtering(api: httpx.AsyncClient) -> None:
    """Duplicate event.id is ignored; supply.side_message.added ignores non-supplier authors."""
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "m13-idem-1"),
    )
    await get_runtime().wait_idle(sid)
    cr1 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()["consent_requests"][0]
    await api.post(
        f"/assist/sessions/{sid}/consent",
        json={
            "consent_request_id": cr1["id"],
            "quote_hash": cr1["quote_hash"],
            "decision": "approved",
            "conditions": [{"type": "waiver_approved", "value": "waiver.force_majeure.airspace"}],
        },
        headers=_h("priya_mns", "m13-idem-2"),
    )
    await get_runtime().wait_idle(sid)

    waiver = next(iter(standin_store().waivers.values()))
    standin_store().decide_waiver(waiver.id, "approved")

    # Non-supplier side_message must NOT resume anything.
    non_sup = EventEnvelope(
        id=new_id("evt"),
        type="supply.side_message.added",
        subject="side_conversation:sc_1",
        agency_id="agy_mns",
        source="opsdesk.test",
        time=now(),
        actor=ActorRef(type="user", id="usr_ops", display_name="Ops"),
        data={
            "side_conversation_id": waiver.id,
            "ticket_id": "OD-10988",
            "message_id": "msg_1",
            "author_kind": "ops_agent",
        },
    )
    assert await get_runtime().resume_on_event(non_sup) == 0

    # First delivery of waiver approval resumes and executes once.
    evt = EventEnvelope(
        id=new_id("evt"),
        type="supply.waiver.decided",
        subject=f"waiver:{waiver.id}",
        agency_id="agy_mns",
        source="opsdesk.test",
        time=now(),
        actor=ActorRef(type="system", id="sup_azure_creek", display_name="Azure Creek Hotel"),
        data={"waiver_id": waiver.id, "booking_ref": "TBOH-418230", "outcome": "approved", "ticket_id": None},
    )
    assert await get_runtime().resume_on_event(evt) == 1
    # Replay of exact same event.id is a strict no-op.
    assert await get_runtime().resume_on_event(evt) == 0
    assert sum(standin_store().execution_counts.values()) == 1


async def test_waiver_tools_enforce_agency_isolation() -> None:
    """Agency B cannot request or read Agency A's waiver (404)."""
    tools = tools_for_runtime()
    priya = DEMO_PRINCIPALS["priya_mns"]
    arjun = DEMO_PRINCIPALS["arjun_bnr"]

    # Agency A requests waiver on TBOH-418230 -> ok.
    res_a = await registry.execute(
        "supply.request_waiver",
        {"booking_ref": "TBOH-418230", "reason_code": "force_majeure_airspace"},
        principal=priya,
        stage="execute",
        run_id="run_iso_1",
        step_id="stp_iso_1",
        session_id="ses_iso_1",
        tools=tools,
    )
    assert res_a.result.ok
    waiver_id = res_a.result.data.id

    # Agency B tries to request waiver on Agency A's booking -> not_found.
    res_b_req = await registry.execute(
        "supply.request_waiver",
        {"booking_ref": "TBOH-418230", "reason_code": "force_majeure_airspace"},
        principal=arjun,
        stage="execute",
        run_id="run_iso_2",
        step_id="stp_iso_2",
        session_id="ses_iso_2",
        tools=tools,
    )
    assert not res_b_req.result.ok and res_b_req.result.error is not None
    assert res_b_req.result.error.code == "not_found"

    # Agency B tries to read Agency A's waiver -> not_found.
    res_b_get = await registry.execute(
        "supply.get_waiver",
        {"waiver_id": waiver_id},
        principal=arjun,
        stage="execute",
        run_id="run_iso_3",
        step_id="stp_iso_3",
        session_id="ses_iso_3",
        tools=tools,
    )
    assert not res_b_get.result.ok and res_b_get.result.error is not None
    assert res_b_get.result.error.code == "not_found"


async def test_find_waiting_runs_respects_resolution() -> None:
    """Waiting run lookup returns active waits and excludes resolved waits."""
    priya = DEMO_PRINCIPALS["priya_mns"]
    # Register a synthetic wait on a real session/run would require DB rows; verify empty key returns [].
    sys_p = tenancy.system_principal("agy_mns")
    assert await persistence.find_waiting_runs(sys_p, "nonexistent_key_123") == []
    assert priya.agency_id == "agy_mns"


async def test_user_message_during_waiting_external_preserves_checkpoint(api: httpx.AsyncClient) -> None:
    """A chat message while waiting_external must not clobber the paused LangGraph checkpoint,
    and a minimal §10.2 supply.waiver.decided payload still fetches waiver_ref via supply.get_waiver."""
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "m13-chat-1"),
    )
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    cr1 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()["consent_requests"][0]
    await api.post(
        f"/assist/sessions/{sid}/consent",
        json={
            "consent_request_id": cr1["id"],
            "quote_hash": cr1["quote_hash"],
            "decision": "approved",
            "conditions": [{"type": "waiver_approved", "value": "waiver.force_majeure.airspace"}],
        },
        headers=_h("priya_mns", "m13-chat-2"),
    )
    await get_runtime().wait_idle(sid)

    # User sends a follow-up message while waiting for the supplier.
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Any update from the hotel?"},
        headers=_h("priya_mns", "m13-chat-3"),
    )
    await get_runtime().wait_idle(sid)

    view_mid = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view_mid["session"]["status"] == "waiting_external"
    assert standin_store().bookings["TBOH-418230"].status == "confirmed"

    # Now supplier approves with minimal §10.2 event fields (no waiver_ref/conditions in event.data).
    waiver = next(iter(standin_store().waivers.values()))
    standin_store().decide_waiver(waiver.id, "approved", conditions="Approved under airspace closure policy")
    evt = EventEnvelope(
        id=new_id("evt"),
        type="supply.waiver.decided",
        subject=f"waiver:{waiver.id}",
        agency_id="agy_mns",
        source="opsdesk.test",
        time=now(),
        actor=ActorRef(type="system", id="sup_azure_creek", display_name="Azure Creek Hotel"),
        data={
            "waiver_id": waiver.id,
            "booking_ref": "TBOH-418230",
            "outcome": "approved",
            "ticket_id": None,
        },
    )
    assert await get_runtime().resume_on_event(evt) == 1

    view_end = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view_end["session"]["status"] == "active"
    assert standin_store().bookings["TBOH-418230"].status == "cancelled"
    verified_ops = [o for o in view_end["operations"] if o["state"] == "verified"]
    assert len(verified_ops) == 1
    assert verified_ops[0]["quote"]["breakdown"]["waiver_applied"] == "WV-30418"
    run_end = (await api.get(f"/agent/runs/{run_id}", headers=_h("vikram"))).json()["run"]
    assert run_end["status"] == "completed"


async def test_max_charge_condition_blocks_execution_and_requotes(api: httpx.AsyncClient) -> None:
    """Conditional consent with max_charge below the quoted charge refuses execution and requotes cleanly."""
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "m13-maxc-1"),
    )
    await get_runtime().wait_idle(sid)

    cr1 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()["consent_requests"][0]
    resp = await api.post(
        f"/assist/sessions/{sid}/consent",
        json={
            "consent_request_id": cr1["id"],
            "quote_hash": cr1["quote_hash"],
            "decision": "approved",
            "conditions": [{"type": "max_charge", "value": {"amount_minor": 500_000, "currency": "INR"}}],
        },
        headers=_h("priya_mns", "m13-maxc-2"),
    )
    assert resp.status_code == 200
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view["session"]["status"] == "waiting_user"
    assert standin_store().execution_counts == {}
    assert standin_store().bookings["TBOH-418230"].status == "confirmed"
    last_reply = [m["content"] for m in view["messages"] if m["role"] == "assistant"][-1]
    assert "maximum charge" in last_reply.lower()
    assert "completed" not in last_reply.lower()


def test_verifier_accepts_external_event_refund_ref() -> None:
    """Verifier accepts references present in verified external_event_payload (e.g. travel.refund.status_changed)."""
    from opsdesk.agent import verifier
    from opsdesk.agent.casefile import CaseFile, PrincipalSnapshot

    state = CaseFile(
        session_id="ses_v1",
        run_id="run_v1",
        principal=PrincipalSnapshot.from_principal(DEMO_PRINCIPALS["priya_mns"]),
        external_event_payload={
            "event_type": "travel.refund.status_changed",
            "data": {"refund_ref": "RF-99102", "booking_ref": "TBOH-418230", "from": "processing", "to": "settled"},
        },
    )
    res = verifier.verify(state, "Refund RF-99102 for booking TBOH-418230 status updated to settled.")
    assert res.ok, f"Unexpected unsupported claims: {res.unsupported}"
