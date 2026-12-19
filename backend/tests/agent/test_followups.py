"""Frozen-clock tests for M1-17: follow-ups via jobs, re-check, ticket update, notify, resume, and handoff."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import text

from opsdesk.agent import api as agent_api
from opsdesk.agent import jobs as agent_jobs
from opsdesk.agent import persistence, registry
from opsdesk.agent.followups import FOLLOW_UP_JOB_KIND, run_follow_up_job
from opsdesk.agent.runtime import get_runtime
from opsdesk.agent.standins import RefundSnapshot, standin_store, tools_for_runtime
from opsdesk.agent.testing import store as agent_store
from opsdesk.cases import public as cases_public
from opsdesk.core import db, jobs, tenancy, time
from opsdesk.core.money import Money
from opsdesk.core.pagination import PageParams
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers
from opsdesk.platform import public as platform

T0 = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)


def _h(user: str, key: str | None = None) -> dict[str, str]:
    headers = auth_headers(DEMO_PRINCIPALS[user])
    if key:
        headers["Idempotency-Key"] = key
    return headers


async def _clear_pending_jobs() -> None:
    with tenancy.use(tenancy.system_principal()):
        async with db.session() as dbs:
            await dbs.execute(text("DELETE FROM platform.job WHERE state IN ('queued', 'running')"))


@pytest.fixture(autouse=True)
async def fresh_follow_up_env(
    migrated_db: None,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[None]:
    _ = migrated_db
    standin_store.cache_clear()
    agent_store.cache_clear()
    get_runtime().clear_stream_logs()
    jobs.register_jobs(agent_jobs.JOBS)
    await _clear_pending_jobs()
    monkeypatch.setattr(agent_api, "STREAM_DELAY_S", 0)
    yield
    await get_runtime().close()
    await _clear_pending_jobs()
    standin_store.cache_clear()
    agent_store.cache_clear()


async def _create_ticket(
    booking_ref: str,
    *,
    title: str,
    intent_code: str = "refund_status",
    case_group_id: str | None = None,
    step_id: str = "stp_tkt",
) -> str:
    principal = DEMO_PRINCIPALS["priya_mns"]
    args: dict[str, object] = {
        "title": title,
        "description": f"Follow-up test ticket for {booking_ref}",
        "booking_ref": booking_ref,
        "intent_code": intent_code,
    }
    if case_group_id:
        args["case_group_id"] = case_group_id
    call = await registry.execute(
        "cases.create_ticket",
        args,
        principal=principal,
        stage="converse",
        run_id="run_test_fup",
        step_id=step_id,
        tools=tools_for_runtime(),
    )
    assert call.result.ok and call.result.data is not None
    return str(call.result.data.id)


async def _ticket_messages(api: httpx.AsyncClient, ticket_id: str) -> list[str]:
    resp = await api.get(f"/tickets/{ticket_id}/messages", headers=_h("vikram"))
    assert resp.status_code == 200
    return [str(m["body"]) for m in resp.json()["items"]]


async def _ticket_status(ticket_id: str) -> str:
    principal = DEMO_PRINCIPALS["anita"]
    with tenancy.use(principal):
        tkt = await cases_public.get_ticket(ticket_id)
    return tkt.status


async def test_frozen_clock_refund_settled_updates_ticket_and_notifies(api: httpx.AsyncClient) -> None:
    """Frozen-clock test: refund_status follow-up does not fire early, fires at due_at, resolves ticket & notifies."""
    principal = DEMO_PRINCIPALS["priya_mns"]

    with time.frozen(T0):
        standin_store().add_refund(
            RefundSnapshot(
                ref="RF-99001",
                booking_ref="TBOH-421664",
                agency_id="agy_mns",
                amount=Money(amount_minor=3_900_000),
                status="processing",
                age_days=2,
                initiated_at=T0 - timedelta(days=2),
                updated_at=T0,
            )
        )
        ticket_id = await _create_ticket("TBOH-421664", title="Refund check TBOH-421664", step_id="stp_tkt_1")
        due_at = T0 + timedelta(hours=24)

        sched = await registry.execute(
            "agent.schedule_follow_up",
            {"ticket_id": ticket_id, "due_at": due_at, "check": "refund_status"},
            principal=principal,
            stage="converse",
            run_id="run_fup_sched_1",
            step_id="stp_sched_1",
            ticket_id=ticket_id,
            tools=tools_for_runtime(),
        )
        assert sched.result.ok and sched.result.data is not None
        follow_up = sched.result.data
        assert follow_up.state == "scheduled"

        # Before due_at, job must NOT run.
        assert not await jobs.run_next_job()

    # Refund settles before due_at.
    with time.frozen(due_at):
        standin_store().add_refund(
            RefundSnapshot(
                ref="RF-99001",
                booking_ref="TBOH-421664",
                agency_id="agy_mns",
                amount=Money(amount_minor=3_900_000),
                status="settled",
                age_days=3,
                initiated_at=T0 - timedelta(days=2),
                updated_at=due_at,
            )
        )
        ran = await jobs.run_next_job()
        assert ran is True
        assert not await jobs.run_next_job()

        updated_fup = await persistence.get_follow_up(principal, follow_up.id)
        assert updated_fup is not None and updated_fup.state == "done"

        assert await _ticket_status(ticket_id) == "resolved"
        bodies = await _ticket_messages(api, ticket_id)
        assert any("RF-99001" in b and "settled" in b for b in bodies)

        with tenancy.use(principal):
            notif_page = await platform.notification_page(principal.user_id, PageParams(limit=20))
        assert any(
            n.type == "agent.followup.due" and n.data.get("follow_up_id") == follow_up.id for n in notif_page.items
        )

        # Follow-up run is recorded in agent.run with trigger="follow_up".
        runs = await persistence.list_runs_filtered(DEMO_PRINCIPALS["anita"], ticket_id=ticket_id)
        assert any(r.trigger == "follow_up" and r.status == "completed" for r in runs)

        # Re-running the handler is idempotent (no duplicate notes).
        note_count_before = len(bodies)
        await run_follow_up_job(
            {
                "follow_up_id": follow_up.id,
                "ticket_id": ticket_id,
                "check": "refund_status",
                "agency_id": principal.agency_id,
                "requested_by_user_id": principal.user_id,
                "requested_by_role": principal.role,
            }
        )
        assert len(await _ticket_messages(api, ticket_id)) == note_count_before


async def test_frozen_clock_overdue_refund_hands_off_and_notifies(api: httpx.AsyncClient) -> None:
    """When an overdue refund is still pending at follow-up due_at, create HandoffBrief, escalate/route, notify."""
    principal = DEMO_PRINCIPALS["priya_mns"]

    with time.frozen(T0):
        ticket_id = await _create_ticket("TBOH-415907", title="Overdue refund TBOH-415907", step_id="stp_tkt_2")
        due_at = T0 + timedelta(hours=12)

        sched = await registry.execute(
            "agent.schedule_follow_up",
            {"ticket_id": ticket_id, "due_at": due_at, "check": "refund_status"},
            principal=principal,
            stage="converse",
            run_id="run_fup_sched_2",
            step_id="stp_sched_2",
            ticket_id=ticket_id,
            tools=tools_for_runtime(),
        )
        assert sched.result.ok and sched.result.data is not None
        follow_up = sched.result.data

    with time.frozen(due_at):
        assert await jobs.run_next_job()

        updated_fup = await persistence.get_follow_up(principal, follow_up.id)
        assert updated_fup is not None and updated_fup.state == "done"

        brief = await persistence.get_brief_for_ticket(DEMO_PRINCIPALS["anita"], ticket_id)
        assert brief is not None
        assert "TBOH-415907" in brief.bookings
        assert any("RF-77120" in u for u in brief.unresolved)

        bodies = await _ticket_messages(api, ticket_id)
        assert any("RF-77120" in b and "escalation" in b.lower() for b in bodies)

        runs = await persistence.list_runs_filtered(DEMO_PRINCIPALS["anita"], ticket_id=ticket_id)
        assert any(r.trigger == "follow_up" and r.status == "handed_off" for r in runs)


async def test_frozen_clock_waiver_follow_up_resumes_waiting_session(api: httpx.AsyncClient) -> None:
    """When supplier waiver is approved before follow-up due_at, the follow-up job resumes the waiting session."""
    with time.frozen(T0):
        # Start a cancellation session on TBOH-418230 and approve with conditional waiver_approved.
        sess = (await api.post("/assist/sessions", headers=_h("priya_mns"), json={})).json()
        session_id = sess["id"]
        msg_resp = await api.post(
            f"/assist/sessions/{session_id}/messages",
            headers=_h("priya_mns", "m17-wvr-1"),
            json={"content": "Please cancel TBOH-418230"},
        )
        assert msg_resp.status_code == 202
        await get_runtime().wait_idle(session_id)

        view = (await api.get(f"/assist/sessions/{session_id}", headers=_h("priya_mns"))).json()
        pending_cr = next(cr for cr in view["consent_requests"] if cr["state"] == "pending")
        consent_resp = await api.post(
            f"/assist/sessions/{session_id}/consent",
            headers=_h("priya_mns", "m17-wvr-2"),
            json={
                "consent_request_id": pending_cr["id"],
                "quote_hash": pending_cr["quote_hash"],
                "decision": "approved",
                "conditions": [
                    {"type": "waiver_approved", "value": "waiver.force_majeure.airspace"},
                    {"type": "max_charge", "value": {"amount_minor": 0, "currency": "INR"}},
                ],
            },
        )
        assert consent_resp.status_code == 200
        await get_runtime().wait_idle(session_id)

        waiting_view = (await api.get(f"/assist/sessions/{session_id}", headers=_h("priya_mns"))).json()
        assert waiting_view["session"]["status"] == "waiting_external"
        ticket_id = waiting_view["issues"][0]["ticket_id"]
        assert ticket_id is not None

        # Verify execute.py automatically scheduled a waiver_answer follow-up!
        fups = await persistence.list_follow_ups_for_ticket(DEMO_PRINCIPALS["priya_mns"], ticket_id)
        waiver_fup = next((f for f in fups if f.check == "waiver_answer"), None)
        assert waiver_fup is not None and waiver_fup.state == "scheduled"
        due_at = waiver_fup.due_at

        # Approve the waiver in the stand-in store (without directly firing the event).
        waiver_id = next(iter(standin_store().waivers.keys()))
        standin_store().decide_waiver(waiver_id, "approved", conditions="Approved due to DXB airspace restriction")

        # Job must not fire before due_at.
        assert not await jobs.run_next_job()

    # Advance frozen clock to due_at: follow-up fires, sees waiver approved, and resumes the session!
    with time.frozen(due_at):
        assert await jobs.run_next_job()
        await get_runtime().wait_idle(session_id)

        final_view = (await api.get(f"/assist/sessions/{session_id}", headers=_h("priya_mns"))).json()
        assert final_view["session"]["status"] == "active"
        assert any(op["state"] == "verified" for op in final_view["operations"])

        updated_fup = await persistence.get_follow_up(DEMO_PRINCIPALS["priya_mns"], waiver_fup.id)
        assert updated_fup is not None and updated_fup.state == "done"


async def test_frozen_clock_reconfirmation_and_agency_isolation(api: httpx.AsyncClient) -> None:
    """Reconfirmation follow-up resolves ticket with HL-55102; foreign agency cannot read follow-ups."""
    priya = DEMO_PRINCIPALS["priya_mns"]
    arjun = DEMO_PRINCIPALS["arjun_bnr"]

    with time.frozen(T0):
        ticket_id = await _create_ticket(
            "TBOH-421664",
            title="Reconfirm Harbourlight TBOH-421664",
            intent_code="reconfirmation",
            step_id="stp_tkt_3",
        )
        due_at = T0 + timedelta(hours=6)
        sched = await registry.execute(
            "agent.schedule_follow_up",
            {"ticket_id": ticket_id, "due_at": due_at, "check": "reconfirmation"},
            principal=priya,
            stage="converse",
            run_id="run_fup_sched_3",
            step_id="stp_sched_3",
            ticket_id=ticket_id,
            tools=tools_for_runtime(),
        )
        assert sched.result.ok and sched.result.data is not None
        follow_up = sched.result.data

        # Agency isolation: Arjun (agy_bnr) cannot read Monsoon's follow-up row.
        assert await persistence.get_follow_up(arjun, follow_up.id) is None
        assert await persistence.list_follow_ups_for_ticket(arjun, ticket_id) == []

    with time.frozen(due_at):
        assert await jobs.run_next_job()
        assert await _ticket_status(ticket_id) == "resolved"
        bodies = await _ticket_messages(api, ticket_id)
        assert any("HL-55102" in b for b in bodies)
        assert FOLLOW_UP_JOB_KIND in {spec.kind for spec in agent_jobs.JOBS}


async def test_frozen_clock_waiver_silence_hands_off_and_notifies(api: httpx.AsyncClient) -> None:
    """When supplier stays silent past due_at, waiver_answer follow-up creates HandoffBrief, escalates, notifies."""
    priya = DEMO_PRINCIPALS["priya_mns"]

    with time.frozen(T0):
        sess = (await api.post("/assist/sessions", headers=_h("priya_mns"), json={})).json()
        session_id = sess["id"]
        await api.post(
            f"/assist/sessions/{session_id}/messages",
            headers=_h("priya_mns", "m17-sil-1"),
            json={"content": "Please cancel TBOH-418230"},
        )
        await get_runtime().wait_idle(session_id)

        view = (await api.get(f"/assist/sessions/{session_id}", headers=_h("priya_mns"))).json()
        pending_cr = next(cr for cr in view["consent_requests"] if cr["state"] == "pending")
        await api.post(
            f"/assist/sessions/{session_id}/consent",
            headers=_h("priya_mns", "m17-sil-2"),
            json={
                "consent_request_id": pending_cr["id"],
                "quote_hash": pending_cr["quote_hash"],
                "decision": "approved",
                "conditions": [
                    {"type": "waiver_approved", "value": "waiver.force_majeure.airspace"},
                    {"type": "max_charge", "value": {"amount_minor": 0, "currency": "INR"}},
                ],
            },
        )
        await get_runtime().wait_idle(session_id)

        waiting_view = (await api.get(f"/assist/sessions/{session_id}", headers=_h("priya_mns"))).json()
        ticket_id = waiting_view["issues"][0]["ticket_id"]
        assert ticket_id is not None

        fups = await persistence.list_follow_ups_for_ticket(priya, ticket_id)
        waiver_fup = next((f for f in fups if f.check == "waiver_answer"), None)
        assert waiver_fup is not None
        due_at = waiver_fup.due_at

        # Supplier does NOT respond before due_at.
        assert not await jobs.run_next_job()

    with time.frozen(due_at):
        assert await jobs.run_next_job()

        updated_fup = await persistence.get_follow_up(priya, waiver_fup.id)
        assert updated_fup is not None and updated_fup.state == "done"

        brief = await persistence.get_brief_for_ticket(DEMO_PRINCIPALS["anita"], ticket_id)
        assert brief is not None
        assert "TBOH-418230" in brief.bookings
        assert any("WV-30418" in u for u in brief.unresolved)

        bodies = await _ticket_messages(api, ticket_id)
        assert any("WV-30418" in b and "has not responded" in b.lower() for b in bodies)

        runs = await persistence.list_runs_filtered(DEMO_PRINCIPALS["anita"], ticket_id=ticket_id)
        assert any(r.trigger == "follow_up" and r.status == "handed_off" for r in runs)

        # Open supplier wait is resolved, session exits waiting_external, and issue is marked handed_off.
        open_waits = await persistence.find_open_waits_for_session(
            tenancy.system_principal("agy_mns"), session_id, waiting_for="supplier"
        )
        assert open_waits == []
        after_view = (await api.get(f"/assist/sessions/{session_id}", headers=_h("priya_mns"))).json()
        assert after_view["session"]["status"] == "active"
        assert after_view["issues"][0]["status"] == "handed_off"


async def test_verified_cancellation_with_refund_schedules_follow_up(api: httpx.AsyncClient) -> None:
    """Verified cancellation with refund automatically persists a refund_status follow-up & enqueues a job."""
    priya = DEMO_PRINCIPALS["priya_mns"]

    with time.frozen(T0):
        sess = (await api.post("/assist/sessions", headers=_h("priya_mns"), json={})).json()
        session_id = sess["id"]
        await api.post(
            f"/assist/sessions/{session_id}/messages",
            headers=_h("priya_mns", "m17-ver-1"),
            json={"content": "Please cancel TBOH-418230"},
        )
        await get_runtime().wait_idle(session_id)

        view = (await api.get(f"/assist/sessions/{session_id}", headers=_h("priya_mns"))).json()
        pending_cr = next(cr for cr in view["consent_requests"] if cr["state"] == "pending")
        await api.post(
            f"/assist/sessions/{session_id}/consent",
            headers=_h("priya_mns", "m17-ver-2"),
            json={
                "consent_request_id": pending_cr["id"],
                "quote_hash": pending_cr["quote_hash"],
                "decision": "approved",
            },
        )
        await get_runtime().wait_idle(session_id)

        done_view = (await api.get(f"/assist/sessions/{session_id}", headers=_h("priya_mns"))).json()
        ticket_id = done_view["issues"][0]["ticket_id"]
        assert ticket_id is not None

        fups = await persistence.list_follow_ups_for_ticket(priya, ticket_id)
        refund_fup = next((f for f in fups if f.check == "refund_status"), None)
        assert refund_fup is not None
        assert refund_fup.state == "scheduled"
        assert refund_fup.due_at > T0
        # Job must not run before due_at.
        assert not await jobs.run_next_job()


async def test_frozen_clock_in_sla_refund_reschedules_follow_up(api: httpx.AsyncClient) -> None:
    """When a refund is still processing within SLA at due_at, log a note and schedule the next check."""
    priya = DEMO_PRINCIPALS["priya_mns"]

    with time.frozen(T0):
        standin_store().add_refund(
            RefundSnapshot(
                ref="RF-99002",
                booking_ref="TBOH-421664",
                agency_id="agy_mns",
                amount=Money(amount_minor=1_200_000),
                status="processing",
                age_days=2,
                initiated_at=T0 - timedelta(days=2),
                updated_at=T0,
            )
        )
        ticket_id = await _create_ticket("TBOH-421664", title="In-SLA refund TBOH-421664", step_id="stp_tkt_insla")
        due_at = T0 + timedelta(days=1)

        sched = await registry.execute(
            "agent.schedule_follow_up",
            {"ticket_id": ticket_id, "due_at": due_at, "check": "refund_status"},
            principal=priya,
            stage="converse",
            run_id="run_fup_sched_insla",
            step_id="stp_sched_insla",
            ticket_id=ticket_id,
            tools=tools_for_runtime(),
        )
        assert sched.result.ok and sched.result.data is not None
        first_fup = sched.result.data

    with time.frozen(due_at):
        assert await jobs.run_next_job()
        # Next rescheduled follow-up is in the future, so no second job runs now.
        assert not await jobs.run_next_job()

        fups = await persistence.list_follow_ups_for_ticket(priya, ticket_id)
        assert len(fups) == 2
        assert fups[0].id == first_fup.id and fups[0].state == "done"
        assert fups[1].state == "scheduled" and fups[1].due_at > due_at

        bodies = await _ticket_messages(api, ticket_id)
        assert any("RF-99002" in b and "next check scheduled" in b.lower() for b in bodies)
        assert await persistence.get_brief_for_ticket(DEMO_PRINCIPALS["anita"], ticket_id) is None


async def test_frozen_clock_waiver_follow_up_cancels_when_ticket_already_resolved(api: httpx.AsyncClient) -> None:
    """If the ticket is already resolved before a waiver_answer follow-up fires, cancel cleanly without notes."""
    priya = DEMO_PRINCIPALS["priya_mns"]

    with time.frozen(T0):
        ticket_id = await _create_ticket("TBOH-418230", title="Resolved waiver TBOH-418230", step_id="stp_tkt_res")
        due_at = T0 + timedelta(hours=24)
        sched = await registry.execute(
            "agent.schedule_follow_up",
            {"ticket_id": ticket_id, "due_at": due_at, "check": "waiver_answer"},
            principal=priya,
            stage="execute",
            run_id="run_fup_sched_res",
            step_id="stp_sched_res",
            ticket_id=ticket_id,
            tools=tools_for_runtime(),
        )
        assert sched.result.ok and sched.result.data is not None
        follow_up = sched.result.data

        # Resolve the ticket before due_at.
        await registry.execute(
            "cases.update_ticket",
            {"ticket_id": ticket_id, "status": "resolved", "reason": "Waiver arrived early"},
            principal=priya,
            stage="execute",
            run_id="run_fup_resolve_early",
            step_id="stp_resolve_early",
            ticket_id=ticket_id,
            tools=tools_for_runtime(),
        )
        note_count_before = len(await _ticket_messages(api, ticket_id))

    with time.frozen(due_at):
        assert await jobs.run_next_job()
        updated = await persistence.get_follow_up(priya, follow_up.id)
        assert updated is not None and updated.state == "cancelled"
        assert len(await _ticket_messages(api, ticket_id)) == note_count_before


async def test_frozen_clock_refund_reschedule_cap_hands_off_cleanly(api: httpx.AsyncClient) -> None:
    """After MAX_REFUND_FOLLOW_UPS checks on a still-processing refund, create HandoffBrief cleanly without looping."""
    priya = DEMO_PRINCIPALS["priya_mns"]

    with time.frozen(T0):
        standin_store().add_refund(
            RefundSnapshot(
                ref="RF-99003",
                booking_ref="TBOH-421664",
                agency_id="agy_mns",
                amount=Money(amount_minor=1_500_000),
                status="processing",
                age_days=2,
                initiated_at=T0 - timedelta(days=2),
                updated_at=T0,
            )
        )
        ticket_id = await _create_ticket("TBOH-421664", title="Stuck refund TBOH-421664", step_id="stp_tkt_cap")
        # Simulate a verified cancellation ticket that was resolved before refund follow-up fires.
        await registry.execute(
            "cases.update_ticket",
            {"ticket_id": ticket_id, "status": "resolved", "reason": "Cancellation verified"},
            principal=priya,
            stage="execute",
            run_id="run_cap_resolve",
            step_id="stp_cap_resolve",
            ticket_id=ticket_id,
            tools=tools_for_runtime(),
        )
        due1 = T0 + timedelta(days=1)
        await registry.execute(
            "agent.schedule_follow_up",
            {"ticket_id": ticket_id, "due_at": due1, "check": "refund_status"},
            principal=priya,
            stage="execute",
            run_id="run_cap_sched_1",
            step_id="stp_cap_sched_1",
            ticket_id=ticket_id,
            tools=tools_for_runtime(),
        )

    # Check 1 -> reschedules check 2.
    with time.frozen(due1):
        assert await jobs.run_next_job()
        fups = await persistence.list_follow_ups_for_ticket(priya, ticket_id)
        assert len(fups) == 2
        due2 = fups[1].due_at

    # Check 2 -> reschedules check 3.
    with time.frozen(due2):
        assert await jobs.run_next_job()
        fups = await persistence.list_follow_ups_for_ticket(priya, ticket_id)
        assert len(fups) == 3
        due3 = fups[2].due_at

    # Check 3 (cap reached) -> creates HandoffBrief cleanly without invalid transition or extra reschedule.
    with time.frozen(due3):
        assert await jobs.run_next_job()
        fups = await persistence.list_follow_ups_for_ticket(priya, ticket_id)
        assert len(fups) == 3
        assert all(f.state == "done" for f in fups)
        assert await persistence.get_brief_for_ticket(DEMO_PRINCIPALS["anita"], ticket_id) is not None
        runs = await persistence.list_runs_filtered(DEMO_PRINCIPALS["anita"], ticket_id=ticket_id)
        handed_off = next(r for r in runs if r.trigger == "follow_up" and r.status == "handed_off")
        detail = await persistence.load_run_detail(DEMO_PRINCIPALS["anita"], handed_off.id)
        assert detail is not None and not any(s.status == "error" for s in detail.steps)
        bodies = await _ticket_messages(api, ticket_id)
        assert any("RF-99003" in b and "3/3" in b for b in bodies)
