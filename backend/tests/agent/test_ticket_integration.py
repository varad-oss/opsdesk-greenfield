"""Tests for M1-14: Ticket integration (one ticket per issue, case group, notes, status, timeline, routing hints)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta

import httpx
import pytest

from opsdesk.agent import api as agent_api
from opsdesk.agent import public, tickets
from opsdesk.agent.casefile import CaseFile, PrincipalSnapshot
from opsdesk.agent.nodes import NodeHooks
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.schemas import CaseIssue
from opsdesk.agent.standins import RefundSnapshot, standin_store
from opsdesk.agent.testing import store
from opsdesk.core.events import EventEnvelope
from opsdesk.core.ids import new_id
from opsdesk.core.money import Money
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


FLAGSHIP_MSG = (
    "Hi, Mr & Mrs Rao were flying BOM-DXB on SkyIndus SI 421 but the airline cancelled it because of the airspace "
    "closure, notice attached. Please cancel their Dubai hotel without charges. Also the Kapoor refund for Phuket "
    "still hasn't come, it's been 9 days. And can you check the Singapore booking for Ms Iyer next month is "
    "reconfirmed?"
)


async def test_f1_three_issues_create_three_linked_tickets_with_notes_status_timeline(
    api: httpx.AsyncClient,
) -> None:
    """Flagship F1 creates 3 linked assistant tickets sharing case_group_id == session_id,
    with internal notes, status transitions, timeline entries, and triage visibility."""
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": FLAGSHIP_MSG},
        headers=_h("priya_mns", "m14-f1-1"),
    )
    await get_runtime().wait_idle(sid)

    view1 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view1["session"]["status"] == "waiting_user"
    issues = view1["issues"]
    assert len(issues) == 3

    ticket_ids = [i["ticket_id"] for i in issues]
    assert all(isinstance(tid, str) and tid.startswith("tkt_") for tid in ticket_ids)
    assert len(set(ticket_ids)) == 3
    assert set(ticket_ids) <= set(view1["session"]["ticket_ids"])

    # Fetch all 3 tickets via M2 Cases API as staff.
    tickets_by_ref: dict[str, dict[str, object]] = {}
    for tid in ticket_ids:
        t_resp = await api.get(f"/tickets/{tid}", headers=_h("vikram"))
        assert t_resp.status_code == 200
        t = t_resp.json()
        assert t["created_via"] == "assistant"
        assert t["case_group_id"] == sid
        tickets_by_ref[str(t["booking_ref"])] = t

    assert set(tickets_by_ref.keys()) == {"TBOH-418230", "TBOH-415907", "TBOH-421664"}

    # All 3 tickets are linked to each other by case_group.
    cancel_tid = str(tickets_by_ref["TBOH-418230"]["id"])
    refund_tid = str(tickets_by_ref["TBOH-415907"]["id"])
    reconf_tid = str(tickets_by_ref["TBOH-421664"]["id"])

    linked_resp = await api.get(f"/tickets/{cancel_tid}/linked", headers=_h("vikram"))
    assert linked_resp.status_code == 200
    linked_map = {item["ticket"]["id"]: item["link"]["reason"] for item in linked_resp.json()}
    assert linked_map.get(reconf_tid) == "case_group"
    assert linked_map.get(refund_tid) == "case_group"

    # 1. Reconfirmation ticket (TBOH-421664): resolved with internal note (HL-55102) + timeline.
    assert tickets_by_ref["TBOH-421664"]["status"] == "resolved"
    reconf_msgs = (await api.get(f"/tickets/{reconf_tid}/messages", headers=_h("vikram"))).json()["items"]
    assert any(m["kind"] == "internal" and "HL-55102" in m["body"] for m in reconf_msgs)
    reconf_tl = (await api.get(f"/tickets/{reconf_tid}/timeline", headers=_h("vikram"))).json()["items"]
    reconf_tl_types = {e["type"] for e in reconf_tl}
    assert {"ticket.created", "message.internal", "ticket.status_changed"} <= reconf_tl_types

    # 2. Overdue refund ticket (TBOH-415907): handed off with brief + internal handoff note.
    assert tickets_by_ref["TBOH-415907"]["status"] in {"escalated", "open", "new"}
    refund_msgs = (await api.get(f"/tickets/{refund_tid}/messages", headers=_h("vikram"))).json()["items"]
    assert any(m["kind"] == "internal" and "Handoff brief" in m["body"] for m in refund_msgs)

    # 3. Actionable cancellation ticket (TBOH-418230): visible in triage while awaiting consent.
    assert tickets_by_ref["TBOH-418230"]["status"] == "new"
    triage_ids = {t["id"] for t in (await api.get("/views/triage", headers=_h("vikram"))).json()["items"]}
    assert cancel_tid in triage_ids
    cancel_msgs_mid = (await api.get(f"/tickets/{cancel_tid}/messages", headers=_h("vikram"))).json()["items"]
    assert any(m["kind"] == "internal" and "quote" in m["body"].lower() for m in cancel_msgs_mid)

    # Approve consent -> execute -> verify -> cancellation ticket transitions to resolved with verified note.
    cr = view1["consent_requests"][0]
    resp = await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr["id"], "quote_hash": cr["quote_hash"], "decision": "approved"},
        headers=_h("priya_mns", "m14-f1-2"),
    )
    assert resp.status_code == 200
    await get_runtime().wait_idle(sid)

    cancel_after = (await api.get(f"/tickets/{cancel_tid}", headers=_h("vikram"))).json()
    assert cancel_after["status"] == "resolved"
    cancel_msgs_end = (await api.get(f"/tickets/{cancel_tid}/messages", headers=_h("vikram"))).json()["items"]
    assert any(m["kind"] == "internal" and "verified" in m["body"].lower() for m in cancel_msgs_end)
    cancel_tl = (await api.get(f"/tickets/{cancel_tid}/timeline", headers=_h("vikram"))).json()["items"]
    assert {"ticket.created", "message.internal", "ticket.status_changed"} <= {e["type"] for e in cancel_tl}


async def test_waiver_loop_transitions_ticket_pending_then_resolved_without_duplicates(
    api: httpx.AsyncClient,
) -> None:
    """Conditional waiver wait moves ticket new -> open -> pending; supplier approval + verify resolves it
    without creating duplicate tickets across requote rounds."""
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "m14-wv-1"),
    )
    await get_runtime().wait_idle(sid)

    view1 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    tid = view1["issues"][0]["ticket_id"]
    assert isinstance(tid, str) and tid.startswith("tkt_")
    cr1 = view1["consent_requests"][0]

    # Conditional waiver approval -> pauses in waiting_external, ticket moves new -> open -> pending.
    await api.post(
        f"/assist/sessions/{sid}/consent",
        json={
            "consent_request_id": cr1["id"],
            "quote_hash": cr1["quote_hash"],
            "decision": "approved",
            "conditions": [{"type": "waiver_approved", "value": "waiver.force_majeure.airspace"}],
        },
        headers=_h("priya_mns", "m14-wv-2"),
    )
    await get_runtime().wait_idle(sid)

    t_mid = (await api.get(f"/tickets/{tid}", headers=_h("vikram"))).json()
    assert t_mid["status"] == "pending"
    msgs_mid = (await api.get(f"/tickets/{tid}/messages", headers=_h("vikram"))).json()["items"]
    assert any(m["kind"] == "internal" and "WV-30418" in m["body"] for m in msgs_mid)

    # Supplier approves waiver -> requote ₹0 -> execute -> verify -> ticket resolves (still same single ticket).
    waiver = next(iter(standin_store().waivers.values()))
    decided = standin_store().decide_waiver(
        waiver.id, "approved", conditions="Force majeure airspace waiver WV-30418 approved"
    )
    evt = EventEnvelope(
        id=new_id("evt"),
        type="supply.waiver.decided",
        subject=f"waiver:{decided.id}",
        agency_id="agy_mns",
        source="opsdesk.test",
        time=now(),
        actor=ActorRef(type="system", id="sup_azure_creek", display_name="Azure Creek Hotel"),
        data={
            "waiver_id": decided.id,
            "waiver_ref": decided.waiver_ref,
            "booking_ref": "TBOH-418230",
            "outcome": "approved",
            "conditions": decided.conditions,
            "ticket_id": tid,
        },
    )
    await public.resume_on_event(evt)

    view_end = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    assert view_end["issues"][0]["ticket_id"] == tid
    assert view_end["session"]["ticket_ids"] == [tid]

    t_end = (await api.get(f"/tickets/{tid}", headers=_h("vikram"))).json()
    assert t_end["status"] == "resolved"
    msgs_end = (await api.get(f"/tickets/{tid}/messages", headers=_h("vikram"))).json()["items"]
    bodies = [m["body"] for m in msgs_end if m["kind"] == "internal"]
    assert any("WV-30418" in b and "approved" in b.lower() for b in bodies)
    assert any("verified" in b.lower() and "₹0" in b for b in bodies)


async def test_declined_consent_resolves_ticket_with_withdrawal_note(api: httpx.AsyncClient) -> None:
    """Declining consent resolves the issue's ticket with a withdrawal note and executes nothing."""
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "m14-dec-1"),
    )
    await get_runtime().wait_idle(sid)

    view1 = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    tid = view1["issues"][0]["ticket_id"]
    cr = view1["consent_requests"][0]

    await api.post(
        f"/assist/sessions/{sid}/consent",
        json={"consent_request_id": cr["id"], "quote_hash": cr["quote_hash"], "decision": "declined"},
        headers=_h("priya_mns", "m14-dec-2"),
    )
    await get_runtime().wait_idle(sid)

    assert standin_store().execution_counts == {}
    t_end = (await api.get(f"/tickets/{tid}", headers=_h("vikram"))).json()
    assert t_end["status"] == "resolved"
    msgs = (await api.get(f"/tickets/{tid}/messages", headers=_h("vikram"))).json()["items"]
    assert any(m["kind"] == "internal" and "declined" in m["body"].lower() for m in msgs)


async def test_within_sla_refund_creates_and_resolves_ticket(api: httpx.AsyncClient) -> None:
    """A refund within SLA creates a linked assistant ticket, logs an internal note, and resolves it."""
    base = now()
    standin_store().side_conversations.clear()
    standin_store().refunds["RF-77120"] = RefundSnapshot(
        ref="RF-77120",
        booking_ref="TBOH-415907",
        agency_id="agy_mns",
        amount=Money(amount_minor=4_275_000, currency="INR"),
        status="processing",
        age_days=3,
        initiated_at=base - timedelta(days=3),
        updated_at=base - timedelta(days=1),
    )

    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": FLAGSHIP_MSG},
        headers=_h("priya_mns", "m14-rf-1"),
    )
    await get_runtime().wait_idle(sid)

    view = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()
    refund_issue = next(i for i in view["issues"] if i["intent_code"] == "refund_status")
    tid = refund_issue["ticket_id"]
    assert isinstance(tid, str) and tid.startswith("tkt_")

    t = (await api.get(f"/tickets/{tid}", headers=_h("vikram"))).json()
    assert t["created_via"] == "assistant"
    assert t["case_group_id"] == sid
    assert t["status"] == "resolved"
    msgs = (await api.get(f"/tickets/{tid}/messages", headers=_h("vikram"))).json()["items"]
    assert any(m["kind"] == "internal" and "RF-77120" in m["body"] for m in msgs)


async def test_assistant_tickets_enforce_agency_isolation(api: httpx.AsyncClient) -> None:
    """Agency B receives 404 when reading Agency A's assistant-created ticket, messages, or timeline."""
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": "Please cancel TBOH-418230"},
        headers=_h("priya_mns", "m14-iso-1"),
    )
    await get_runtime().wait_idle(sid)

    tid = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()["issues"][0]["ticket_id"]
    assert (await api.get(f"/tickets/{tid}", headers=_h("priya_mns"))).status_code == 200
    assert (await api.get(f"/tickets/{tid}", headers=_h("arjun_bnr"))).status_code == 404
    assert (await api.get(f"/tickets/{tid}/messages", headers=_h("arjun_bnr"))).status_code == 404
    assert (await api.get(f"/tickets/{tid}/timeline", headers=_h("arjun_bnr"))).status_code == 404


async def test_route_with_hints_routes_ticket_with_skill_and_region(api: httpx.AsyncClient) -> None:
    """tickets.route_with_hints invokes cases.route_ticket with derived RoutingHints (skill, region)."""
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    priya = DEMO_PRINCIPALS["priya_mns"]
    issue = CaseIssue(
        id=new_id("iss"),
        session_id=sid,
        ordinal=1,
        intent_code="refund_status",
        summary="Overdue refund on TBOH-415907",
        status="open",
    )
    state = CaseFile(
        session_id=sid,
        run_id=new_id("run"),
        principal=PrincipalSnapshot.from_principal(priya),
        issues=[issue],
        booking_ref_by_issue={issue.id: "TBOH-415907"},
        bookings={"TBOH-415907": standin_store().bookings["TBOH-415907"]},
    )
    hooks = NodeHooks(emit=lambda *_args, **_kwargs: None, interrupt=lambda _p: {})

    tid = await tickets.ensure_ticket(state, hooks, issue=issue, stage="handoff")
    assert tid is not None
    # Idempotent second call returns exact same ticket_id without creating a duplicate.
    tid2 = await tickets.ensure_ticket(state, hooks, issue=issue, stage="handoff")
    assert tid2 == tid

    from opsdesk.agent import handoff_composer

    hints = handoff_composer.routing_hints_for_issue(state, issue)
    assert hints == {"skill": "refunds", "region": "southeast_asia"}

    routed = await tickets.route_with_hints(state, hooks, issue=issue, ticket_id=tid, stage="handoff")
    assert routed is True

    route_steps = [s for s in state.steps if s.name == "cases.route_ticket"]
    assert len(route_steps) == 1
    assert route_steps[0].status == "ok"

    # Calling update_status("resolved") twice is idempotent and does not fail on resolved -> resolved.
    assert await tickets.update_status(state, hooks, ticket_id=tid, status="resolved", stage="execute", key="res_1")
    assert await tickets.update_status(state, hooks, ticket_id=tid, status="resolved", stage="execute", key="res_2")
    # Attempting to move a resolved ticket back to pending returns False cleanly without error steps.
    assert not await tickets.update_status(state, hooks, ticket_id=tid, status="pending", stage="execute", key="res_3")
    assert not any(s.status == "error" for s in state.steps)


async def test_runs_filtered_by_any_f1_ticket_id(api: httpx.AsyncClient) -> None:
    """GET /agent/runs?ticket_id=... finds the run for every linked ticket in an F1 session."""
    sid = (await api.post("/assist/sessions", json={}, headers=_h("priya_mns"))).json()["id"]
    sent = await api.post(
        f"/assist/sessions/{sid}/messages",
        json={"content": FLAGSHIP_MSG},
        headers=_h("priya_mns", "m14-runs-1"),
    )
    run_id = sent.json()["run_id"]
    await get_runtime().wait_idle(sid)

    issues = (await api.get(f"/assist/sessions/{sid}", headers=_h("priya_mns"))).json()["issues"]
    assert len(issues) == 3
    for issue in issues:
        tid = issue["ticket_id"]
        runs_resp = await api.get("/agent/runs", params={"ticket_id": tid}, headers=_h("vikram"))
        assert runs_resp.status_code == 200
        run_ids = {r["id"] for r in runs_resp.json()["items"]}
        assert run_id in run_ids
