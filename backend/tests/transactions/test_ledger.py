"""Exercise the real scoped service and provider against PostgreSQL with the contract clock."""

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import text

from opsdesk.core import jobs, tenancy, time
from opsdesk.core.config import get_settings
from opsdesk.core.errors import ProblemError
from opsdesk.core.events import EventEnvelope
from opsdesk.core.money import Money
from opsdesk.core.scenario import SeedContext
from opsdesk.core.testing import DEMO_PRINCIPALS, as_user
from opsdesk.core.types import ActorRef
from opsdesk.knowledge.seed import seed as seed_knowledge
from opsdesk.seed.scenarios.flagship import flagship
from opsdesk.seed.seed import load
from opsdesk.transactions import ledger, public
from opsdesk.transactions.events import enqueue_confirmation
from opsdesk.transactions.execution import confirm
from opsdesk.transactions.seed import reset_bookings
from opsdesk.transactions.testing import fail_once
from opsdesk.travel import public as travel
from opsdesk.travel.seed import seed as seed_travel

REF = "TBOH-418230"
AGENCY = DEMO_PRINCIPALS["priya_mns"]
ACTOR = ActorRef.from_principal(AGENCY)


@pytest.fixture(autouse=True)
async def scenario(api, frozen_clock, owner_session):
    ctx = SeedContext(session=owner_session, now=frozen_clock)
    await seed_travel(ctx, flagship(frozen_clock))
    await reset_bookings(ctx, [REF, "TBOH-430115"])
    await seed_knowledge(ctx, flagship(frozen_clock))
    await owner_session.commit()
    prior = set(await owner_session.scalars(text("SELECT id FROM travel.refund")))
    with tenancy.use(AGENCY):
        yield
    # Remove only the synthetic provider effects created during these tests.
    await owner_session.rollback()
    await reset_bookings(ctx, [REF, "TBOH-430115"])
    created = set(await owner_session.scalars(text("SELECT id FROM travel.refund"))) - prior
    for refund_id in created:
        await owner_session.execute(text("DELETE FROM travel.refund WHERE id=:id"), {"id": refund_id})
    await seed_travel(ctx, flagship(frozen_clock))
    await owner_session.commit()


async def start(ref=REF, kind="cancel_booking", params=None, ticket=None):
    q = await public.quote(kind, ref, [], params or {}, ledger.current_actor())
    return await public.open_operation(q.id, ticket, None, ledger.current_actor())


async def consent(op, conditions=None, decision="approved"):
    return await public.record_consent(
        op.id, op.quote.quote_hash, decision, conditions or [], ledger.current_actor(), "assistant_card"
    )


async def test_lifecycle_and_worker_replay(owner_session, frozen_clock):
    op = await start()
    assert op.quote.breakdown.charge == Money.rupees(18400)
    assert op.quote.breakdown.refund == Money.rupees(36800)
    assert [h.state for h in op.history] == ["proposed", "quoted", "awaiting_consent"]
    with pytest.raises(ProblemError, match="consent_required"):
        await public.execute(op.id, ACTOR, "once")
    await consent(op, [public.ConsentCondition(type="max_charge", value=op.quote.breakdown.charge)])
    a, b = await asyncio.gather(*(public.execute(op.id, ACTOR, "once") for _ in range(2)))
    assert a == b and a.state == "submitted" and a.attempts == 1
    assert not a.external_ref and (await travel.get_booking(REF)).status == "confirmed"
    with pytest.raises(ProblemError, match="invalid_transition"):
        await public.verify(op.id)
    submitted = (
        (
            await owner_session.execute(
                text("SELECT * FROM platform.outbox_event WHERE subject=:id AND data->>'to'='submitted'"), {"id": op.id}
            )
        )
        .mappings()
        .one()
    )
    event = EventEnvelope.model_validate(submitted)
    await enqueue_confirmation(event)
    await enqueue_confirmation(event)
    due = frozen_clock + timedelta(seconds=get_settings().booking_confirm_delay_s)
    queued = (
        (
            await owner_session.execute(
                text(
                    "SELECT run_at FROM platform.job WHERE kind='transactions.confirm' AND payload->>'operation_id'=:id"
                ),
                {"id": op.id},
            )
        )
        .scalars()
        .one()
    )
    assert queued == due
    with time.frozen(due):
        for _ in range(40):
            if (await public.get(op.id)).state == "confirmed":
                break
            assert await jobs.run_next_job()
        with tenancy.use(tenancy.system_principal("agy_mns")):
            await confirm(op.id)
        confirmed = await public.get(op.id)
        assert confirmed.state == "confirmed" and confirmed.external_ref.startswith("CNX-")
        assert (await travel.get_booking(REF)).status == "cancelled"
        refunds = [r for r in await travel.get_refunds(REF) if r.operation_id == op.id]
        assert len(refunds) == 1 and refunds[0].status == "initiated"
        assert refunds[0].amount == Money.rupees(36800) and refunds[0].expected_by > due
        verified = await public.verify(op.id)
        assert verified.state == "verified"
        assert await public.verify(op.id) == verified == await public.execute(op.id, ACTOR, "once")
        with pytest.raises(ProblemError, match="conflict"):
            await public.execute(op.id, ACTOR, "again")
        count = await owner_session.scalar(
            text("SELECT count(*) FROM platform.audit_event WHERE entity_id=:id"), {"id": op.id}
        )
        assert count == len(verified.history)


async def test_high_value_api_approval(api):
    headers = as_user("layla_flc")
    ref = "TBOH-430115"
    base = "/transactions"
    response = await api.post(
        base + "/quotes", json={"operation_type": "cancel_booking", "booking_ref": ref}, headers=headers
    )
    assert response.status_code == 200, response.text
    q = response.json()
    assert q["breakdown"]["charge"]["amount_minor"] == 6000000
    opening = await api.post(
        base + "/operations", json={"quote_id": q["id"]}, headers=headers | {"Idempotency-Key": "open"}
    )
    assert opening.status_code == 200, opening.text
    path = base + "/operations/" + opening.json()["id"]
    data = {"decision": "approved", "channel": "assistant_card", "quote_hash": q["quote_hash"]}
    result = await api.post(path + "/consent", json=data, headers=headers | {"Idempotency-Key": "consent"})
    assert result.status_code == 200, result.text
    assert (await api.get(path, headers=as_user("priya_mns"))).status_code == 404
    execute_headers = headers | {"Idempotency-Key": "execute"}
    assert (await api.post(path + "/execute", headers=execute_headers)).json()["code"] == "approval_required"
    manager = as_user("esha")
    pending = await api.get(base + "/approvals", headers=manager)
    assert pending.status_code == 200, pending.text
    request = next(a for a in pending.json()["items"] if a["operation_id"] == opening.json()["id"])
    assert request["operation"]["state"] == "awaiting_approval"
    url = base + "/approvals/" + request["id"] + "/approve"
    body = {"note": "Agency confirmed the entire charge."}
    assert (await api.post(url, json=body, headers=as_user("anita"))).status_code == 403
    assert (await api.post(url, json=body, headers=manager)).json()["state"] == "approved"
    for action in ("requote", "withdraw", "execute"):
        stale = await api.post(path + "/" + action, params={"expected_hash": "old"}, headers=execute_headers)
        assert stale.json()["code"] == "consent_mismatch"
    assert (await api.get(path, headers=headers)).json()["state"] == "approved"
    reviewed = {"expected_hash": q["quote_hash"]}
    result = await api.post(path + "/execute", params=reviewed, headers=execute_headers)
    assert result.status_code == 200 and result.json()["state"] == "submitted", result.text
    replay = await api.post(path + "/execute", params=reviewed, headers=execute_headers)
    assert replay.json() == result.json()
    changed = await api.post(path + "/execute", headers=execute_headers)
    assert changed.json()["code"] == "idempotency_key_reused"


async def test_hash_expiry_tier_and_requote(frozen_clock):
    arrival = (await travel.get_booking(REF)).items[0].check_in_at
    boundary = arrival - timedelta(hours=24)
    with time.frozen(boundary - timedelta(minutes=4)):
        op = await start()
        assert op.quote.valid_until == boundary
        with pytest.raises(ProblemError, match="consent_mismatch"):
            await public.record_consent(op.id, "different", "approved", [], ACTOR, "assistant_card")
        await consent(op)
    with time.frozen(boundary):
        with pytest.raises(ProblemError, match="quote_expired"):
            await public.execute(op.id, ACTOR, "retry")
        assert (await public.get(op.id)).state == "expired"
        fresh = await ledger.refresh(op.id)
        assert fresh.quote.quote_hash != op.quote.quote_hash and fresh.consent_id is None
        assert fresh.quote.breakdown.charge == Money.rupees(55200)
        with pytest.raises(ProblemError, match="consent_mismatch"):
            await consent(op)
        with pytest.raises(ProblemError, match="consent_required"):
            await public.execute(op.id, ACTOR, "retry")
        await consent(fresh)
        old = (await public.get(op.id)).approval_id
        await ledger.refresh(op.id)
        with tenancy.use(DEMO_PRINCIPALS["esha"]), pytest.raises(ProblemError, match="invalid_transition"):
            await ledger.decide(old, "approved", "Obsolete")
        with pytest.raises(ProblemError, match="conflict"):
            await public.open_operation(fresh.quote.id, None, None, ACTOR)


async def test_decline_conditions_and_tenant_guards():
    op = await start()
    with tenancy.use(DEMO_PRINCIPALS["arjun_bnr"]):
        with pytest.raises(ProblemError, match="not_found"):
            await public.get(op.id)
        with pytest.raises(ProblemError, match="not_found"):
            await public.quote("cancel_booking", REF, [], {}, ledger.current_actor())
    with tenancy.use(DEMO_PRINCIPALS["admin"]), pytest.raises(ProblemError, match="forbidden"):
        await consent(op)
    with pytest.raises(ProblemError, match="forbidden"):
        await public.execute(op.id, ActorRef.from_principal(DEMO_PRINCIPALS["esha"]), "fake")
    with pytest.raises(ProblemError, match="policy_violation"):
        await start(params={"charge": 0, "waiver_approved": True})
    await consent(op, decision="declined")
    assert (await public.get(op.id)).state == "withdrawn"
    with pytest.raises(ProblemError, match="invalid_transition"):
        await public.execute(op.id, ACTOR, "no")
    for condition in [
        public.ConsentCondition(type="max_charge", value=Money.rupees(18399)),
        public.ConsentCondition(type="waiver_approved"),
    ]:
        other = await start()
        await consent(other, [condition])
        with pytest.raises(ProblemError, match="consent_mismatch"):
            await public.execute(other.id, ACTOR, "bad")
        assert (await public.get(other.id)).attempts == 0
        await ledger.refresh(other.id, withdraw=True)


async def test_retry_rejection_and_wrong_refund(owner_session):
    op = await start()
    await consent(op)
    with fail_once("upstream_rejected"), pytest.raises(ProblemError, match="upstream_rejected"):
        await public.execute(op.id, ACTOR, "no")
    with pytest.raises(ProblemError, match="upstream_rejected"):
        await public.execute(op.id, ACTOR, "no")
    await ledger.refresh(op.id, withdraw=True)
    op = await start()
    await consent(op)
    with fail_once("upstream_unavailable"), pytest.raises(ProblemError, match="upstream_unavailable"):
        await public.execute(op.id, ACTOR, "yes")
    failed = await public.get(op.id)
    assert failed.state == "failed" and failed.last_error.code == "upstream_unavailable"
    with pytest.raises(ProblemError, match="conflict"):
        await public.execute(op.id, ACTOR, "new-key")
    retry = await public.execute(op.id, ACTOR, "yes")
    assert retry.state == "submitted" and retry.attempts == 2 and not retry.last_error
    with tenancy.use(tenancy.system_principal("agy_mns")):
        await confirm(op.id)
    await owner_session.execute(text("UPDATE travel.refund SET amount=amount-1 WHERE operation_id=:id"), {"id": op.id})
    await owner_session.commit()
    mismatch = await public.verify(op.id)
    assert mismatch.state == "failed" and "refund" in mismatch.last_error.detail
    assert await public.execute(op.id, ACTOR, "yes") == mismatch
    for withdraw in (False, True):
        with pytest.raises(ProblemError, match="invalid_transition"):
            await ledger.refresh(op.id, withdraw=withdraw)


async def test_amendment_blocks_competing_cancellation_and_invalidates_stale_consent():
    before = (await travel.get_booking(REF)).items[0]
    op = await start(kind="change_dates", params={"check_in": (before.check_in + timedelta(days=1)).isoformat()})
    stale = await public.quote("cancel_booking", REF, [], {}, ACTOR)
    with pytest.raises(ProblemError, match="conflict"):
        await public.open_operation(stale.id, None, None, ACTOR)
    await consent(op)
    await public.execute(op.id, ACTOR, "move")
    with pytest.raises(ProblemError, match="conflict"):
        await public.open_operation(stale.id, None, None, ACTOR)
    with tenancy.use(tenancy.system_principal("agy_mns")):
        await confirm(op.id)
    verified = await public.verify(op.id)
    assert verified.state == "verified" and verified.external_ref.startswith("AMD-") and not verified.refund_ref
    after = (await travel.get_booking(REF)).items[0]
    assert after.check_in_at == before.check_in_at + timedelta(days=1)
    assert after.check_out == before.check_out + timedelta(days=1)
    other = await public.open_operation(stale.id, None, None, ACTOR)
    await consent(other)
    with pytest.raises(ProblemError, match="consent_mismatch"):
        await public.execute(other.id, ACTOR, "old")


async def test_timeline_and_approval_rejection(owner_session, frozen_clock):
    with tenancy.use(DEMO_PRINCIPALS["anita"]):
        await load(flagship(frozen_clock))
        with pytest.raises(ProblemError, match="validation_failed"):
            await start(ticket="tkt_10996")
        op = await start(ref="TBOH-430115", ticket="tkt_10996")
        await consent(op)
        pending = await public.get(op.id)
    with tenancy.use(DEMO_PRINCIPALS["vikram"]):
        await ledger.decide(pending.approval_id, "rejected", "Request needs review.")
        result = await public.get(op.id)
        assert result.state == "withdrawn"
        timeline = await owner_session.scalars(
            text(
                "SELECT data->>'to' FROM cases.timeline_event "
                "WHERE ticket_id='tkt_10996' AND data->>'operation_id'=:id ORDER BY seq"
            ),
            {"id": op.id},
        )
        assert list(timeline) == [h.state for h in result.history]


async def test_recheck_supplier_approval_before_execution(owner_session):
    from opsdesk.core.ids import new_id
    from opsdesk.supply.models import WaiverRequestRow

    waiver_id = new_id("wvr")
    owner_session.add(
        WaiverRequestRow(
            id=waiver_id,
            booking_ref=REF,
            supplier_id="sup_azure_creek",
            agency_id="agy_mns",
            side_conversation_id="sdc_waiver",
            state="approved",
            details={"item_ids": ["bki_418230_1"], "waiver_ref": "WVR-TEST", "conditions": "Apply to this stay only."},
        )
    )
    await owner_session.commit()
    op = await start(params={"waiver_id": waiver_id})
    assert op.quote.breakdown.charge == Money.zero() and op.quote.conditions_text == "Apply to this stay only."
    await consent(op, [public.ConsentCondition(type="waiver_approved", value=waiver_id)])
    with tenancy.use(DEMO_PRINCIPALS["esha"]):
        await ledger.decide((await public.get(op.id)).approval_id, "approved", "Full refund")
    await owner_session.execute(
        text("UPDATE supply.waiver_request SET state='declined' WHERE id=:id"), {"id": waiver_id}
    )
    await owner_session.commit()
    with pytest.raises(ProblemError, match="consent_mismatch"):
        await public.execute(op.id, ACTOR, "waive")


async def test_coordinator_requires_a_bound_decision_and_replays_each_step():
    from opsdesk.core.testing import tool_context
    from opsdesk.transactions.schemas import ConsentInput
    from opsdesk.transactions.tools import ledger_tools

    async def proof(ctx, decision):
        if decision.consent_request_id != "crq_current":
            raise ProblemError("consent_required")
        return ConsentInput(
            quote_hash=decision.quote_hash,
            decision="approved",
            channel="assistant_card",
            evidence_message_id="amsg_test",
        )

    specs = {s.name.split(".")[1]: s for s in ledger_tools(proof)}
    assert not specs["execute_operation"].model_visible and not specs["record_consent"].model_visible
    assert specs["execute_operation"].requires_consent

    from opsdesk.core.ids import new_id

    run_id = new_id("run")

    async def call(name, **args):
        spec = specs[name]
        ctx = tool_context(AGENCY.as_ai_agent(), f"{run_id}:{name}").model_copy(update={"session_id": "ses_demo"})
        return await spec.handler(ctx, spec.input_model.model_validate(args))

    data = {"booking_ref": REF, "operation_type": "cancel_booking"}
    first = await call("quote_operation", **data)
    assert first.ok, first.error
    op = first.data.operation
    assert op.created_by.on_behalf_of == AGENCY.user_id
    assert (await call("quote_operation", **data)).data == first.data
    assert (
        await call("quote_operation", **(data | {"booking_ref": "TBOH-421664"}))
    ).error.code == "idempotency_key_reused"
    args = {"operation_id": op.id, "quote_hash": op.quote.quote_hash}
    assert (await call("execute_operation", **args)).error.code == "consent_required"
    missing = await call("record_consent", decision="approved", consent_request_id="crq_other", **args)
    assert missing.error.code == "consent_required"
    for _ in range(2):
        recorded = await call("record_consent", decision="approved", consent_request_id="crq_current", **args)
        assert recorded.ok and recorded.data.state == "consented"
    for _ in range(2):
        submitted = await call("execute_operation", **args)
        assert submitted.ok and submitted.data.state == "submitted" and submitted.data.attempts == 1
    assert (await call("get_operation", operation_id=op.id)).data.state == "submitted"
    with tenancy.use(tenancy.system_principal("agy_mns")):
        await confirm(op.id)
    assert (await call("verify_operation", operation_id=op.id)).data.state == "verified"


async def test_disabled_rule_blocks_offer_and_quote(owner_session, frozen_clock):
    ctx = SeedContext(session=owner_session, now=frozen_clock)
    disabled = flagship(frozen_clock)
    disabled.sections["knowledge"]["rules"]["retention.date_change.same_rate"]["enabled"] = False
    await seed_knowledge(ctx, disabled)
    await owner_session.commit()
    try:
        assert await travel.find_alternatives(REF) == []
        with pytest.raises(ProblemError, match="policy_violation"):
            await start(kind="change_dates", params={"check_in": (frozen_clock + timedelta(days=3)).date().isoformat()})
    finally:
        await seed_knowledge(ctx, flagship(frozen_clock))
        await owner_session.commit()


async def test_snapshot_and_concurrent_proposals_share_one_booking_lock():
    quotes = await asyncio.gather(*(public.quote("cancel_booking", REF, [], {}, ACTOR) for _ in range(2)))
    results = await asyncio.gather(
        *(public.open_operation(q.id, None, None, ACTOR) for q in quotes), return_exceptions=True
    )
    (op,) = [r for r in results if isinstance(r, public.Operation)]
    (conflict,) = [r for r in results if isinstance(r, ProblemError)]
    assert conflict.code == "conflict"
    (summary,) = (await travel.get_booking(REF)).open_operations
    assert (summary.id, summary.type, summary.state, summary.charge) == (
        op.id,
        "cancel_booking",
        "awaiting_consent",
        op.quote.breakdown.charge,
    )
    with tenancy.use(DEMO_PRINCIPALS["arjun_bnr"]), pytest.raises(ProblemError, match="not_found"):
        await travel.get_booking(REF)
    await ledger.refresh(op.id, withdraw=True)
    assert not (await travel.get_booking(REF)).open_operations


async def test_expired_operation_cannot_reclaim_a_new_consent_slot():
    op = await start()
    with time.frozen(op.quote.valid_until):
        assert not (await travel.get_booking(REF)).open_operations
        replacement = await start()
        with pytest.raises(ProblemError, match="conflict"):
            await ledger.refresh(op.id)
        assert [o.id for o in (await travel.get_booking(REF)).open_operations] == [replacement.id]


@pytest.mark.parametrize("withdraw", [True, False])
async def test_pre_submission_failure_can_be_abandoned_or_requoted(withdraw):
    op = await start()
    await consent(op)
    with fail_once("upstream_unavailable"), pytest.raises(ProblemError, match="upstream_unavailable"):
        await public.execute(op.id, ACTOR, "original")
    with time.frozen(op.quote.valid_until):
        with pytest.raises(ProblemError, match="quote_expired"):
            await public.execute(op.id, ACTOR, "original")
        fresh = await ledger.refresh(op.id, withdraw=withdraw)
        if withdraw:
            assert fresh.state == "withdrawn"
            assert not (await travel.get_booking(REF)).open_operations
            return
        assert fresh.state == "awaiting_consent" and fresh.quote.id != op.quote.id
        assert not fresh.consent_id and not fresh.approval_id and not fresh.last_error
        with pytest.raises(ProblemError, match="consent_required"):
            await public.execute(op.id, ACTOR, "renewed")
        await consent(fresh)
        with pytest.raises(ProblemError, match="conflict"):
            await public.execute(op.id, ACTOR, "original")
        assert (await public.execute(op.id, ACTOR, "renewed")).state == "submitted"


@pytest.mark.parametrize(("creator", "recorder"), [("vikram", "vikram"), ("anita", "vikram"), ("vikram", "anita")])
async def test_approval_requires_a_different_human(creator, recorder):
    with tenancy.use(DEMO_PRINCIPALS[creator]):
        op = await start(ref="TBOH-430115")
    with tenancy.use(DEMO_PRINCIPALS[recorder]):
        await consent(op)
        approval_id = (await public.get(op.id)).approval_id
    with tenancy.use(DEMO_PRINCIPALS["vikram"]):
        with pytest.raises(ProblemError, match="forbidden"):
            await ledger.decide(approval_id, "approved", "Reviewed")
        assert (await public.get(op.id)).state == "awaiting_approval"
    with tenancy.use(DEMO_PRINCIPALS["esha"]):
        assert (await ledger.decide(approval_id, "approved", "Independent review")).state == "approved"


async def test_admin_reset_removes_verified_change_and_reloads_historical_refund(api):
    op = await start()
    await consent(op)
    await public.execute(op.id, ACTOR, "reset-test")
    with tenancy.use(tenancy.system_principal("agy_mns")):
        await confirm(op.id)
    verified = await public.verify(op.id)
    assert verified.state == "verified" and verified.refund_ref
    assert await travel.get_refunds(booking_ref=REF)
    result = await api.post("/demo/reset", json={"scenario": "flagship"}, headers=as_user("admin"))
    assert result.status_code == 200, result.text
    with tenancy.use(AGENCY):
        booking = await travel.get_booking(REF)
        assert booking.status == "confirmed" and not booking.open_operations
        assert not await public.list_operations(booking_ref=REF)
        assert not await travel.get_refunds(booking_ref=REF)
        assert len(await travel.get_refunds(refund_ref="RF-77120")) == 1
        with pytest.raises(ProblemError, match="not_found"):
            await public.get(op.id)
        with pytest.raises(ProblemError, match="not_found"):
            await public.open_operation(op.quote.id, None, None, ACTOR)
    with tenancy.use(tenancy.system_principal("agy_mns")):
        await confirm(op.id)
