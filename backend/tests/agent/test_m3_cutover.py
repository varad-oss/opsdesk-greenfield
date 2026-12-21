"""Real M3 tool cutover and API-restart durability tests (M1-05 & M1-18).

Runs with `use_standin_tools(False)` against real Postgres-backed M3 travel, transactions, and supply tools.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import text

from opsdesk.agent import public as agent_public
from opsdesk.agent.runtime import get_runtime, set_runtime
from opsdesk.agent.standins import tools_for_runtime
from opsdesk.agent.testing import store
from opsdesk.core import db, events, jobs, tenancy, time
from opsdesk.core.config import get_settings
from opsdesk.core.scenario import SeedContext
from opsdesk.core.testing import DEMO_PRINCIPALS, auth_headers
from opsdesk.main import create_app
from opsdesk.seed.scenarios.flagship import flagship
from opsdesk.transactions import public as transactions_public
from opsdesk.transactions.events import enqueue_confirmation
from opsdesk.travel import public as travel_public
from opsdesk.travel.seed import seed as seed_travel

pytestmark = pytest.mark.real_m3_tools

PRIYA = DEMO_PRINCIPALS["priya_mns"]
VIKRAM = DEMO_PRINCIPALS["vikram"]


@pytest.fixture(autouse=True)
async def _seed_flagship_m3(frozen_clock, owner_session):
    """Seed flagship travel/supply data in Postgres and restore cleanly after each test."""
    ctx = SeedContext(session=owner_session, now=frozen_clock)
    await seed_travel(ctx, flagship(frozen_clock))
    await owner_session.commit()
    prior_refunds = set(await owner_session.scalars(text("SELECT id FROM travel.refund")))
    yield
    await owner_session.rollback()
    created_refunds = set(await owner_session.scalars(text("SELECT id FROM travel.refund"))) - prior_refunds
    for refund_id in created_refunds:
        await owner_session.execute(text("DELETE FROM travel.refund WHERE id=:id"), {"id": refund_id})
    await owner_session.execute(text("DELETE FROM agent.bulk_plan WHERE disruption_id = 'dsr_dxb'"))
    # Restore wall-clock flagship bookings so later tests without frozen_clock (e.g. routing) see today's check-in.
    real_now = datetime.now(UTC)
    await seed_travel(SeedContext(session=owner_session, now=real_now), flagship(real_now))
    await owner_session.commit()


async def _confirm_submitted_operation(owner_session, op_id: str, frozen_clock) -> None:
    """Drive M3's async `transactions.confirm` job and deliver outbox events to the agent runtime."""
    submitted_row = (
        (
            await owner_session.execute(
                text("SELECT * FROM platform.outbox_event WHERE subject=:id AND data->>'to'='submitted'"),
                {"id": op_id},
            )
        )
        .mappings()
        .one()
    )
    await enqueue_confirmation(events.EventEnvelope.model_validate(submitted_row))

    due = frozen_clock + timedelta(seconds=get_settings().booking_confirm_delay_s + 1)
    with time.frozen(due):
        for _ in range(40):
            with tenancy.use(PRIYA):
                if (await transactions_public.get(op_id)).state == "confirmed":
                    break
            ran = await jobs.run_next_job()
            if not ran:
                break

        confirmed_row = (
            (
                await owner_session.execute(
                    text("SELECT * FROM platform.outbox_event WHERE subject=:id AND data->>'to'='confirmed'"),
                    {"id": op_id},
                )
            )
            .mappings()
            .one()
        )
        await agent_public.resume_on_event(events.EventEnvelope.model_validate(confirmed_row))


async def test_m3_tools_are_active_by_default():
    tools = tools_for_runtime()
    for name in (
        "travel.get_booking",
        "travel.search_bookings",
        "travel.get_cancellation_policy",
        "travel.get_refunds",
        "travel.get_payments",
        "travel.get_flight_status",
        "travel.get_advisories",
        "travel.find_alternatives",
        "transactions.quote_operation",
        "transactions.get_operation",
        "transactions.record_consent",
        "transactions.execute_operation",
        "transactions.verify_operation",
        "supply.list_side_conversations",
        "supply.request_waiver",
        "supply.get_waiver",
        "supply.reconfirm_booking",
        "documents.analyze_document",
        "documents.get_analysis",
        "knowledge.search",
        "knowledge.get_policy_rule",
    ):
        assert name in tools, f"Missing tool {name}"
        assert tools[name].owner == "M3"
        assert tools[name].handler.__module__ != "opsdesk.agent.standins", f"{name} still points to standin!"


async def test_real_m3_quote_consent_execute_confirm_verify(api, owner_session, frozen_clock):
    headers = auth_headers(PRIYA)
    created = await api.post("/assist/sessions", json={}, headers=headers)
    assert created.status_code == 201, created.text
    session_id = created.json()["id"]

    msg_resp = await api.post(
        f"/assist/sessions/{session_id}/messages",
        json={
            "content": (
                "Hi, Mr & Mrs Rao were flying BOM-DXB on SkyIndus SI 421 but the airline cancelled it "
                "because of the airspace closure, notice attached. Please cancel their Dubai hotel without charges. "
                "Also the Kapoor refund for Phuket still hasn't come, it's been 9 days. "
                "And can you check the Singapore booking for Ms Iyer next month is reconfirmed?"
            )
        },
        headers={**headers, "Idempotency-Key": "m3-cutover-msg-1"},
    )
    assert msg_resp.status_code == 202, msg_resp.text
    await get_runtime().wait_idle(session_id)

    view_resp = await api.get(f"/assist/sessions/{session_id}", headers=headers)
    assert view_resp.status_code == 200, view_resp.text
    view = view_resp.json()
    assert view["session"]["status"] == "waiting_user"
    assert len(view["consent_requests"]) == 1
    cr = view["consent_requests"][0]
    assert cr["state"] == "pending"

    # Real M3 operation exists in Postgres in awaiting_consent state.
    op_id = cr["operation_id"]
    with tenancy.use(PRIYA):
        real_op = await transactions_public.get(op_id)
        assert real_op.state == "awaiting_consent"
        assert real_op.booking_ref == "TBOH-418230"
        assert real_op.quote.breakdown.charge.amount_minor == 1_840_000

    # Approve consent -> M3 execute submits asynchronously, agent pauses in waiting_external without claiming done.
    consent_resp = await api.post(
        f"/assist/sessions/{session_id}/consent",
        json={
            "consent_request_id": cr["id"],
            "quote_hash": cr["quote_hash"],
            "decision": "approved",
        },
        headers={**headers, "Idempotency-Key": "m3-cutover-consent-1"},
    )
    assert consent_resp.status_code == 200, consent_resp.text
    await get_runtime().wait_idle(session_id)

    mid_view = (await api.get(f"/assist/sessions/{session_id}", headers=headers)).json()
    assert mid_view["session"]["status"] == "waiting_external"
    with tenancy.use(PRIYA):
        assert (await transactions_public.get(op_id)).state == "submitted"
        assert (await travel_public.get_booking("TBOH-418230")).status == "confirmed"

    # Run M3's async confirm job and deliver `transactions.operation.state_changed` -> agent verifies!
    await _confirm_submitted_operation(owner_session, op_id, frozen_clock)
    await get_runtime().wait_idle(session_id)

    final_view = (await api.get(f"/assist/sessions/{session_id}", headers=headers)).json()
    assert final_view["session"]["status"] == "active"
    with tenancy.use(PRIYA):
        verified_op = await transactions_public.get(op_id)
        assert verified_op.state == "verified"
        assert verified_op.external_ref and verified_op.external_ref.startswith("CNX-")
        assert (await travel_public.get_booking("TBOH-418230")).status == "cancelled"

    assistant_texts = [m["content"] for m in final_view["messages"] if m["role"] == "assistant"]
    all_assistant = "\n".join(assistant_texts)
    assert "RF-77120" in all_assistant
    assert "HL-55102" in all_assistant
    assert any("verified" in t.lower() or "cancelled" in t.lower() for t in assistant_texts)


async def test_in_flight_run_resumes_cleanly_after_api_restart(owner_session, frozen_clock):
    """Prove an in-flight run paused at consent resumes cleanly from Postgres `agent_ckpt` after API restart."""
    headers = auth_headers(PRIYA)

    # 1. Start session on first app instance and pause at waiting_user (pending consent).
    app_before = create_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_before),
        base_url="http://test/api/v1",
    ) as client_before:
        created = await client_before.post("/assist/sessions", json={}, headers=headers)
        assert created.status_code == 201, created.text
        session_id = created.json()["id"]

        sent = await client_before.post(
            f"/assist/sessions/{session_id}/messages",
            json={"content": "Please cancel TBOH-418230"},
            headers={**headers, "Idempotency-Key": "restart-msg-1"},
        )
        assert sent.status_code == 202, sent.text
        await get_runtime().wait_idle(session_id)

        paused = (await client_before.get(f"/assist/sessions/{session_id}", headers=headers)).json()
        assert paused["session"]["status"] == "waiting_user"
        assert len(paused["consent_requests"]) == 1
        cr = paused["consent_requests"][0]
        msg_count_before_restart = len(paused["messages"])

    # 2. Simulate full API process restart: close runtime pool, clear all in-memory state, dispose engine.
    await get_runtime().close()
    set_runtime(None)
    agent_public._CONSENT_PROOFS.clear()
    store().accepted_messages.clear()
    await db.dispose_engine()

    # 3. Boot fresh app instance and resume the in-flight run via POST /consent.
    app_after = create_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_after),
        base_url="http://test/api/v1",
    ) as client_after:
        consent_resp = await client_after.post(
            f"/assist/sessions/{session_id}/consent",
            json={
                "consent_request_id": cr["id"],
                "quote_hash": cr["quote_hash"],
                "decision": "approved",
            },
            headers={**headers, "Idempotency-Key": "restart-consent-1"},
        )
        assert consent_resp.status_code == 200, consent_resp.text
        await get_runtime().wait_idle(session_id)

        await _confirm_submitted_operation(owner_session, cr["operation_id"], frozen_clock)
        await get_runtime().wait_idle(session_id)

        final_view = (await client_after.get(f"/assist/sessions/{session_id}", headers=headers)).json()
        assert final_view["session"]["status"] == "active"
        # No duplicate consent request was created on resume.
        assert len(final_view["consent_requests"]) == 1
        assert final_view["consent_requests"][0]["state"] == "approved"
        assert len(final_view["messages"]) == msg_count_before_restart + 1

    with tenancy.use(PRIYA):
        verified_op = await transactions_public.get(cr["operation_id"])
        assert verified_op.state == "verified"
        assert (await travel_public.get_booking("TBOH-418230")).status == "cancelled"


async def test_latest_evals_endpoint_returns_real_report(api, tmp_path, monkeypatch):
    from opsdesk.agent.evals import report as eval_report
    from opsdesk.agent.schemas import EvalSummary
    from opsdesk.core.money import Money

    # 1. Empty reports directory returns 404 not_found (never a fabricated stub).
    empty_dir = tmp_path / "empty_reports"
    monkeypatch.setattr(eval_report, "REPORTS_DIR", empty_dir)
    missing_resp = await api.get("/agent/evals/latest", headers=auth_headers(VIKRAM))
    assert missing_resp.status_code == 404, missing_resp.text
    assert missing_resp.json()["code"] == "not_found"

    # 2. When a report file exists in REPORTS_DIR, the endpoint serves its real summary.
    written_dir = tmp_path / "reports"
    sample = eval_report.EvalReport(
        summary=EvalSummary(
            run_id="evr_ci_verified",
            mode="scripted",
            scenarios=44,
            pass_rate=0.682,
            hard_violations={},
            issue_f1=0.92,
            avg_cost_per_resolved=Money.zero(),
            latency_p50_s=0.16,
            latency_p95_s=0.54,
            created_at=time.now(),
        )
    )
    eval_report.write(sample, directory=written_dir)
    monkeypatch.setattr(eval_report, "REPORTS_DIR", written_dir)

    resp = await api.get("/agent/evals/latest", headers=auth_headers(VIKRAM))
    assert resp.status_code == 200, resp.text
    summary = resp.json()
    assert summary["run_id"] == "evr_ci_verified"
    assert summary["scenarios"] == 44
    assert summary["hard_violations"] == {}


async def test_bulk_plan_and_copilot_work_with_real_m3_tools(api):
    # 1. Bulk disruption plan quotes against real M3 transactions.quote_operation and normalizes real M3 policy.
    plan_resp = await api.get("/agent/disruptions/dsr_dxb/plan", headers=auth_headers(VIKRAM))
    assert plan_resp.status_code == 200, plan_resp.text
    plan = plan_resp.json()
    rao_item = next((it for it in plan["items"] if it["booking_ref"] == "TBOH-418230"), None)
    assert rao_item is not None, plan
    assert rao_item["quote_id"] and rao_item["quote_id"].startswith("qte_")
    assert rao_item["recommended_option"]["charge"]["amount_minor"] == 1_840_000
    assert "Azure Creek Hotel" in rao_item["outreach_draft"]

    # 2. Staff copilot reads real M3 booking and cancellation policy cleanly.
    created_ticket = await api.post(
        "/tickets",
        json={
            "agency_id": PRIYA.agency_id,
            "requester_id": PRIYA.user_id,
            "title": "Cancel Rao Dubai stay",
            "description": "Flight SI 421 cancelled; check policy and hotel details for TBOH-418230.",
            "booking_ref": "TBOH-418230",
            "intent_code": "cancellation_waiver",
            "priority": "p2",
            "created_via": "portal",
        },
        headers={**auth_headers(PRIYA), "Idempotency-Key": "m3-cutover-copilot-ticket"},
    )
    assert created_ticket.status_code == 201, created_ticket.text
    ticket_id = created_ticket.json()["id"]

    cop_resp = await api.post(
        f"/agent/tickets/{ticket_id}/copilot",
        json={"ask": "summarize"},
        headers=auth_headers(VIKRAM),
    )
    assert cop_resp.status_code == 200, cop_resp.text
    run_id = cop_resp.json()["run_id"]

    run_resp = await api.get(f"/agent/runs/{run_id}", headers=auth_headers(VIKRAM))
    assert run_resp.status_code == 200, run_resp.text
    claims = "\n".join(f["claim"] for f in run_resp.json()["findings"])
    assert "Azure Creek Hotel" in claims
    assert "₹18,400.00" in claims


def test_tier_charge_matches_m3_ceiling_and_clamping():
    from types import SimpleNamespace

    from opsdesk.agent import adapters
    from opsdesk.agent.standins import BookingSnapshot
    from opsdesk.core.money import Money

    booking = BookingSnapshot(
        ref="TBOH-TEST-1",
        agency_id=PRIYA.agency_id or "agn_mns",
        travellers=["Test Guest"],
        hotel="Test Hotel",
        city="Dubai",
        supplier_id="sup_test",
        nights=3,
        paid=Money(amount_minor=1000),
        check_in=datetime.now(UTC) + timedelta(days=5),
        status="confirmed",
        item_ids=["itm_1"],
        policy=[],
    )
    # Ceiling division on uneven nights: ceil(1000 / 3) == 334, not floor 333.
    assert adapters._tier_charge(SimpleNamespace(charge_type="nights", value=1), booking).amount_minor == 334
    # Item price smaller than total paid: ceil(500 * 33 / 100) == 165.
    assert (
        adapters._tier_charge(
            SimpleNamespace(charge_type="percent", value=33), booking, item_price_minor=500
        ).amount_minor
        == 165
    )
    # Clamped to item price.
    assert (
        adapters._tier_charge(
            SimpleNamespace(charge_type="fixed", value=9999), booking, item_price_minor=400
        ).amount_minor
        == 400
    )


def test_sanitize_agency_findings_strips_internal_thread_metadata():
    from opsdesk.agent.api import _sanitize_agency_findings
    from opsdesk.agent.schemas import Finding
    from opsdesk.core.types import SourceRef

    finding = Finding(
        id="fnd_1",
        issue_id="iss_1",
        claim="Found 1 supplier side conversation(s) for TBOH-418230.",
        data={
            "booking_ref": "TBOH-418230",
            "conversations": [
                {
                    "id": "sc_1",
                    "status": "awaiting_reply",
                    "hours_since_supplier_reply": 4.5,
                    "subject": "Internal escalation",
                    "participants": [{"email": "ops@supplier.example"}],
                    "created_by": "usr_staff",
                    "ticket_id": "tkt_1",
                }
            ],
        },
        source=SourceRef(kind="supplier_system", ref="TBOH-418230", label="Side conversations", as_of=time.now()),
        authority_rank=5,
        confidence=1.0,
    )
    sanitized = _sanitize_agency_findings([finding])
    assert sanitized[0].data["conversations"] == [{"status": "awaiting_reply", "hours_since_supplier_reply": 4.5}]


def test_record_consent_proof_only_if_missing_preserves_existing_proof():
    agent_public._CONSENT_PROOFS.clear()
    agent_public.record_consent_proof(
        "crq_test_1",
        conditions=[{"type": "waiver_approved", "value": True}],
        channel="assistant_card",
    )
    # Existing proof is NOT overwritten when only_if_missing=True.
    agent_public.record_consent_proof("crq_test_1", conditions=[], channel="assistant_message", only_if_missing=True)
    assert agent_public._CONSENT_PROOFS["crq_test_1"]["conditions"] == [{"type": "waiver_approved", "value": True}]
    assert agent_public._CONSENT_PROOFS["crq_test_1"]["channel"] == "assistant_card"

    # After cache clear (restart), hydration repopulates from durable checkpoint values.
    agent_public._CONSENT_PROOFS.clear()
    agent_public.record_consent_proof(
        "crq_test_1",
        conditions=[{"type": "waiver_approved", "value": True}],
        channel="assistant_message",
        evidence_message_id="msg_123",
        only_if_missing=True,
    )
    assert agent_public._CONSENT_PROOFS["crq_test_1"] == {
        "conditions": [{"type": "waiver_approved", "value": True}],
        "channel": "assistant_message",
        "evidence_message_id": "msg_123",
    }
