"""Real portal identities, request replay, supplier events and same-agency quotes."""

from datetime import timedelta

import pytest
from sqlalchemy import text

from opsdesk.cases import public as cases
from opsdesk.core import db, jobs, tenancy, time
from opsdesk.core.config import get_settings
from opsdesk.core.errors import ProblemError
from opsdesk.core.events import EventEnvelope
from opsdesk.core.money import Money
from opsdesk.core.testing import DEMO_PRINCIPALS, as_user
from opsdesk.core.types import ActorRef
from opsdesk.seed.scenarios.flagship import flagship
from opsdesk.seed.seed import load
from opsdesk.supply import public
from opsdesk.supply.events import schedule_response
from opsdesk.supply.jobs import JOBS, respond
from opsdesk.transactions import public as ledger

desk = "/supply/side-conversations"
inbox = "/supplier-portal/inbox"
ref = "TBOH-418230"


def keyed(user, key):
    return as_user(user) | {"Idempotency-Key": key}


@pytest.fixture(autouse=True)
async def world(api, frozen_clock):
    await load(flagship(frozen_clock))


async def request(api, suffix=""):
    response = await api.post(
        "/tickets",
        headers=keyed("priya_mns", "ticket" + suffix),
        json={
            "title": "Request airspace waiver",
            "description": "Our flight was cancelled.",
            "booking_ref": ref,
            "intent_code": "cancellation",
            "agency_id": "agy_mns",
            "requester_id": "usr_priya_mns",
            "created_via": "portal",
        },
    )
    assert response.status_code == 201, response.text
    data = {"ticket_id": response.json()["id"], "booking_ref": ref, "reason_code": "force_majeure_airspace"}
    result = await api.post("/supply/waivers", headers=keyed("anita", "request" + suffix), json=data)
    assert result.status_code == 200, result.text
    again = await api.post("/supply/waivers", headers=keyed("anita", "request" + suffix), json=data)
    assert again.json() == result.json()
    return result.json()


async def test_transfer_does_not_edit_recipients_and_removal_revokes_access(api):
    async def participants():
        response = await api.get(desk, params={"ticket_id": "tkt_10996"}, headers=as_user("anita"))
        assert response.status_code == 200, response.text
        return next(r for r in response.json() if r["id"] == "sdc_10996")["participants"]

    before = await participants()
    assert {p["ref"] for p in before} == {"sup_azure_creek", "tbo_team:hotel-contracting"}
    with tenancy.use(DEMO_PRINCIPALS["anita"]):
        await cases.assign("tkt_10996", "usr_omar")
    assert await participants() == before
    path = desk + "/sdc_10996/messages"
    for name, status in [("priya_mns", 403), ("sup_lotus", 404), ("sup_azure", 200)]:
        assert (await api.get(path, headers=as_user(name))).status_code == status
    body = {"body": "We have an alternative.", "structured": {"outcome": "alternative_offered"}}
    reply = await api.post(path, headers=keyed("sup_azure", "reply"), json=body)
    assert reply.status_code == 200, reply.text
    assert reply.json()["author"]["id"] == "usr_sup_azure"
    assert (await api.post(path, headers=keyed("sup_azure", "reply"), json=body)).json() == reply.json()
    edited = await api.post(
        desk + "/sdc_10996/participants", headers=as_user("anita"), json={"remove": ["sup_azure_creek"]}
    )
    assert edited.status_code == 200, edited.text
    assert (await api.get(path, headers=as_user("sup_azure"))).status_code == 404
    assert (await api.post(path, headers=keyed("sup_azure", "again"), json=body)).status_code == 404
    assert (await api.get(inbox, headers=as_user("anita"))).status_code == 403


async def test_decision_reprices_and_is_final(api, owner_session):
    waiver = await request(api)
    wid = waiver["id"]
    thread = waiver["side_conversation_id"]
    assert thread in [r["id"] for r in (await api.get(inbox, headers=as_user("sup_azure"))).json()]
    assert thread not in [r["id"] for r in (await api.get(inbox, headers=as_user("sup_lotus"))).json()]
    messages = await api.get(desk + "/" + thread + "/messages", headers=as_user("sup_azure"))
    assert messages.json()[0]["structured"]["details"]["waiver_id"] == wid
    path = f"/supplier-portal/waivers/{wid}/decision"
    body = {"outcome": "approved", "note": "Airspace closure confirmed.", "conditions": "This stay only"}
    assert (await api.post(path, headers=as_user("sup_lotus"), json=body)).status_code == 404
    assert (await api.post(path, headers=as_user("anita"), json=body)).status_code == 403
    principal = DEMO_PRINCIPALS["priya_mns"]
    actor = ActorRef.from_principal(principal)
    with tenancy.use(principal):
        before = await ledger.quote("cancel_booking", ref, [], {}, actor)
        with pytest.raises(ProblemError, match="policy_violation"):
            await ledger.quote("cancel_booking", ref, [], {"waiver_id": wid}, actor)
    decision = await api.post(path, headers=as_user("sup_azure"), json=body)
    assert decision.status_code == 200, decision.text
    assert decision.json()["decided_by"]["type"] == "supplier"
    assert (await api.post(path, headers=as_user("sup_azure"), json=body)).status_code == 409
    with tenancy.use(principal):
        quote = await ledger.quote("cancel_booking", ref, [], {"waiver_id": wid}, actor)
        assert quote.breakdown.charge == Money.zero() and quote.breakdown.refund == Money.rupees(55200)
        assert quote.conditions_text == "This stay only" and quote.quote_hash != before.quote_hash
        assert quote.breakdown.waiver_applied == decision.json()["waiver_ref"]
    events = await owner_session.scalars(
        text("SELECT data FROM platform.outbox_event WHERE type='supply.waiver.decided' AND subject=:id"), {"id": wid}
    )
    assert [e["outcome"] for e in events] == ["approved"]


async def test_scheduled_response_and_replay(api, owner_session, monkeypatch, frozen_clock):
    # Only exercise the supplier worker in the shared test database.
    monkeypatch.setattr(jobs, "_registry", {spec.kind: spec for spec in JOBS})
    async with db.session() as s:
        await s.execute(text("DELETE FROM platform.job WHERE kind='supply.respond' AND state='queued'"))
    w = await request(api)

    async def event_for(w):
        row = (
            (
                await owner_session.execute(
                    text(
                        "SELECT * FROM platform.outbox_event WHERE type='supply.side_message.added' "
                        "AND data->>'side_conversation_id'=:id"
                    ),
                    {"id": w["side_conversation_id"]},
                )
            )
            .mappings()
            .one()
        )
        return EventEnvelope.model_validate(row)

    event = await event_for(w)
    query = text("SELECT run_at FROM platform.job WHERE kind='supply.respond' AND payload->>'waiver_id'=:id")
    settings = get_settings()
    monkeypatch.setattr(settings, "supplier_autoresponder", "manual")
    with tenancy.use(tenancy.system_principal("agy_mns")):
        await schedule_response(event)
        assert await owner_session.scalar(query, {"id": w["id"]}) is None
        monkeypatch.setattr(settings, "supplier_autoresponder", "auto")
        await schedule_response(event)
        await schedule_response(event)
        due = frozen_clock + timedelta(seconds=settings.supplier_autoresponder_delay_s)
        assert (await owner_session.scalars(query, {"id": w["id"]})).one() == due
        with time.frozen(due - timedelta(milliseconds=1)):
            assert not await jobs.run_next_job()
            assert (await public.get_waiver(w["id"])).state == "requested"
        with time.frozen(due):
            assert await jobs.run_next_job()
            assert (await public.get_waiver(w["id"])).decided_at == due
            await respond({"waiver_id": w["id"]})
            assert (await public.get_waiver(w["id"])).waiver_ref == "WV-30418"


async def test_previous_demo_callback_cannot_approve_a_new_waiver(api, monkeypatch, frozen_clock):
    monkeypatch.setattr(get_settings(), "supplier_autoresponder", "auto")
    previous = await request(api)
    await load(flagship(frozen_clock), reset=True)
    current = await request(api, "-after-reset")
    assert current["id"] != previous["id"]
    with tenancy.use(tenancy.system_principal("agy_mns")):
        await respond({"waiver_id": previous["id"]})
        assert (await public.get_waiver(current["id"])).state == "requested"


async def test_nudge_cooldown_and_reconfirmation(api, frozen_clock):
    with tenancy.use(DEMO_PRINCIPALS["anita"].as_ai_agent()):
        assert (await public.reconfirm("TBOH-421664")).hotel_confirmation_no == "HL-55102"
        thread = await public.open_side_conversation(
            public.OpenConversation.model_validate(
                {
                    "ticket_id": "tkt_10988",
                    "subject": "Refund release",
                    "participants": [{"kind": "supplier", "ref": "sup_lotus_bay", "display_name": "Lotus Bay"}],
                }
            )
        )
        msg = public.SideMessageInput(body="Please confirm the release date.")
        await public.send_message(thread.id, msg)
        with pytest.raises(ProblemError, match="next supplier nudge"):
            await public.send_message(thread.id, msg)
        with time.frozen(frozen_clock + timedelta(hours=24)):
            await public.send_message(thread.id, msg)


async def test_manual_reply_wins_and_removed_supplier_cannot_decide(api, monkeypatch):
    w = await request(api)
    path = "/supplier-portal/waivers/" + w["id"] + "/decision"
    body = {"outcome": "info_requested", "note": "Please send the airline notice."}
    result = await api.post(path, headers=as_user("sup_azure"), json=body)
    assert result.status_code == 200, result.text
    monkeypatch.setattr(get_settings(), "supplier_autoresponder", "auto")
    with tenancy.use(tenancy.system_principal("agy_mns")):
        await respond({"waiver_id": w["id"]})
        assert (await public.get_waiver(w["id"])).state == "info_requested"
    edit = await api.post(
        desk + "/" + w["side_conversation_id"] + "/participants",
        headers=as_user("anita"),
        json={
            "add": [{"kind": "tbo_team", "ref": "tbo_team:contracting", "display_name": "Contracts"}],
            "remove": ["sup_azure_creek"],
        },
    )
    assert edit.status_code == 200, edit.text
    result = await api.post(path, headers=as_user("sup_azure"), json={"outcome": "approved", "note": "Approved"})
    assert result.status_code == 404


async def test_tool_retry_and_mismatched_request():
    from opsdesk.core.testing import tool_context
    from opsdesk.supply.tools import TOOLS

    tool = next(t for t in TOOLS if t.name == "supply.send_side_message")
    from opsdesk.core.ids import new_id

    principal = DEMO_PRINCIPALS["anita"].as_ai_agent()
    with tenancy.use(principal):
        thread = await public.open_side_conversation(
            public.OpenConversation.model_validate(
                {
                    "ticket_id": "tkt_10996",
                    "subject": "Room release",
                    "participants": [{"kind": "supplier", "ref": "sup_azure_creek", "display_name": "Azure Creek"}],
                }
            )
        )
    ctx = tool_context(principal, new_id("stp"))

    def data(text):
        return tool.input_model.model_validate({"side_conversation_id": thread.id, "body": text})

    first = await tool.handler(ctx, data("Any update?"))
    assert first.ok, first.error
    assert (await tool.handler(ctx, data("Any update?"))).data == first.data
    assert (await tool.handler(ctx, data("Different"))).error.code == "idempotency_key_reused"


async def test_foreign_evidence_and_wrong_booking_are_refused(api):
    h = as_user("anita")
    body = {"ticket_id": "tkt_10996", "booking_ref": ref, "reason_code": "medical"}
    result = await api.post("/supply/waivers", headers=h | {"Idempotency-Key": "wrong"}, json=body)
    assert result.status_code == 422
    body.update(booking_ref="TBOH-430115", evidence_document_ids=["doc_unavailable"])
    result = await api.post("/supply/waivers", headers=h | {"Idempotency-Key": "evidence"}, json=body)
    assert result.status_code == 404
