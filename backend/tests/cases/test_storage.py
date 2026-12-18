"""What storing tickets in Postgres must guarantee (M2-04)."""

import asyncio
from collections.abc import Awaitable
from datetime import timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from opsdesk.cases import public
from opsdesk.cases.public import CreateTicket, Ticket, TicketFilters
from opsdesk.cases.testing import load_demo_tickets
from opsdesk.cases.tools import TOOLS
from opsdesk.core import db, tenancy
from opsdesk.core.errors import ProblemError
from opsdesk.core.tenancy import Principal
from opsdesk.core.testing import DEMO_PRINCIPALS, as_user, tool_context
from opsdesk.core.time import frozen, now

pytestmark = pytest.mark.usefixtures("demo_world")
PRIYA, ARJUN, ANITA = (DEMO_PRINCIPALS[name] for name in ("priya_mns", "arjun_bnr", "anita"))


def new(**changes: Any) -> CreateTicket:
    fields = {
        "agency_id": "agy_mns",
        "requester_id": "usr_priya_mns",
        "title": "Late check-in",
        "description": "Arriving at 2 am.",
        "created_via": "portal",
    }
    return CreateTicket.model_validate(fields | changes)


async def create(principal: Principal = PRIYA, **changes: Any) -> Ticket:
    with tenancy.use(principal):
        return await public.create_ticket(new(**changes))


async def code_of(action: Awaitable[Any]) -> str:
    with pytest.raises(ProblemError) as caught:
        await action
    return caught.value.code


async def rows(principal: Principal, query: str, **params: Any) -> list[Any]:
    with tenancy.use(principal):
        async with db.session() as session:
            return list((await session.execute(text(query), params)).all())


async def test_tickets_survive_a_restart() -> None:
    ticket = await create()
    await db.dispose_engine()
    with tenancy.use(PRIYA):
        assert await public.get_ticket(ticket.id) == ticket


async def test_numbers_are_unique_under_load() -> None:
    tickets = await asyncio.gather(*(create() for _ in range(12)))
    numbers = {t.ticket_number for t in tickets}
    assert len(numbers) == 12
    assert min(numbers) > "OD-11011"


async def test_simultaneous_retries_create_one_ticket(api: httpx.AsyncClient) -> None:
    body = new().model_dump(mode="json")
    headers = as_user("priya_mns") | {"Idempotency-Key": "double-click"}
    answers = await asyncio.gather(*(api.post("/tickets", json=body, headers=headers) for _ in range(5)))
    assert {a.status_code for a in answers} == {201}
    assert len({a.json()["id"] for a in answers}) == 1


async def test_two_people_escalating_at_once_gives_one_escalation() -> None:
    ticket = await create()

    async def escalate() -> str:
        with tenancy.use(ANITA):
            try:
                await public.escalate(ticket.id, "Supplier silent")
            except ProblemError as error:
                return error.code
        return "ok"

    assert sorted(await asyncio.gather(escalate(), escalate())) == ["invalid_transition", "ok"]


async def test_a_refused_change_leaves_nothing_behind() -> None:
    ticket = await create()
    update = next(t for t in TOOLS if t.name == "cases.update_ticket")
    bad = update.input_model.model_validate({"ticket_id": ticket.id, "priority": "p1", "status": "closed"})
    good = update.input_model.model_validate({"ticket_id": ticket.id, "priority": "p1"})
    context = tool_context(ANITA, "same-key")
    assert not (await update.handler(context, bad)).ok
    with tenancy.use(ANITA):
        assert await public.get_ticket(ticket.id) == ticket
    result = await update.handler(context, good)  # a failed attempt does not use up the key
    assert result.ok
    assert result.data.priority == "p1"


async def test_changes_publish_the_contract_events() -> None:
    ticket = await create(booking_ref="TBOH-418230")
    with tenancy.use(ANITA):
        await public.assign(ticket.id, "usr_anita")
        await public.add_message(ticket.id, "public", "On it")
        await public.escalate(ticket.id, "Supplier silent")
    found = await rows(
        ANITA, "SELECT type, agency_id, data FROM platform.outbox_event WHERE subject = :id ORDER BY time", id=ticket.id
    )
    assert sorted(r.type for r in found) == sorted(
        [
            "cases.ticket.created",
            "cases.ticket.assigned",
            "cases.ticket.status_changed",
            "cases.message.added",
            "cases.ticket.status_changed",
            "cases.ticket.escalated",
        ]
    )
    assert {r.agency_id for r in found} == {"agy_mns"}
    assert found[0].data["booking_ref"] == "TBOH-418230"
    assert {"from": "new", "to": "open", "ticket_id": ticket.id} in [r.data for r in found]


async def test_the_database_itself_separates_agencies() -> None:
    ticket = await create(attachment_document_ids=["doc_demo01"])
    with tenancy.use(ANITA):
        await public.add_message(ticket.id, "internal", "Secret")
        await public.escalate(ticket.id, "Supplier silent")
    for table in ("ticket", "ticket_message", "timeline_event", "escalation"):
        query = f"SELECT * FROM cases.{table} WHERE agency_id = 'agy_mns'"
        assert await rows(ANITA, query), table
        assert await rows(PRIYA, query), table
        assert await rows(ARJUN, query) == [], table
    assert await rows(ARJUN, "SELECT * FROM cases.done_once WHERE agency_id = 'agy_mns'") == []
    kinds = await rows(PRIYA, "SELECT DISTINCT kind FROM cases.ticket_message WHERE ticket_id = :id", id=ticket.id)
    assert [r.kind for r in kinds] == ["public"]


async def test_search_treats_wildcards_as_text() -> None:
    ticket = await create(title="100% refund_due")
    with tenancy.use(PRIYA):
        for q, expected in (("100%", [ticket.id]), ("refund_due", [ticket.id]), ("1%d", []), ("refundXdue", [])):
            assert [t.id for t in await public.find_tickets(TicketFilters(q=q))] == expected, q


async def test_text_postgres_cannot_store_is_a_validation_error(api: httpx.AsyncClient) -> None:
    body = new().model_dump(mode="json") | {"title": "a\x00b"}
    response = await api.post("/tickets", json=body, headers=as_user("priya_mns") | {"Idempotency-Key": "nul"})
    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
    assert (await api.get("/tickets", params={"q": "a\x00"}, headers=as_user("anita"))).status_code == 422


@pytest.mark.parametrize("state", ["ok", "at_risk", "breached", "met", "paused"])
async def test_filtering_by_sla_state_agrees_with_the_tickets(state: Any) -> None:
    """The filter runs in SQL and the ticket's own state in Python; they must never disagree."""
    ids = [(await create(priority=p)).id for p in ("p1", "p2", "p3", "p4") for _ in range(2)]
    with tenancy.use(ANITA):
        for ticket_id in ids[1::2]:
            await public.set_status(ticket_id, "open")
            await public.set_status(ticket_id, "pending")
        await public.set_status(ids[0], "resolved")
        for minutes in (0, 59, 60, 61, 119, 120, 121, 360, 1079, 1080, 1081, 1440, 4320, 5000):
            with frozen(now() + timedelta(minutes=minutes)):
                everything = await public.find_tickets()
                filtered = await public.find_tickets(TicketFilters(sla_state=state))
                assert [t.id for t in filtered] == [t.id for t in everything if t.sla.state == state], minutes


async def test_staff_must_name_a_real_agency_and_one_of_its_users(api: httpx.AsyncClient) -> None:
    headers = as_user("anita") | {"Idempotency-Key": "staff"}
    for changes in ({"agency_id": "agy_none"}, {"requester_id": "usr_arjun_bnr"}, {"requester_id": "usr_nobody"}):
        body = new().model_dump(mode="json") | changes
        assert (await api.post("/tickets", json=body, headers=headers)).status_code == 422, changes
    created = await api.post("/tickets", json=new().model_dump(mode="json"), headers=headers)
    assert (created.status_code, created.json()["created_via"]) == (201, "ops")


async def test_tickets_are_assigned_to_staff_only(api: httpx.AsyncClient) -> None:
    for user in ("usr_priya_mns", "usr_nobody", "usr_sup_azure"):
        response = await api.post("/tickets/tkt_11007/assign", json={"assignee_id": user}, headers=as_user("anita"))
        assert response.status_code == 422, user
    body = {"reason": "Help", "to_user_id": "usr_anita"}  # not an escalation manager
    headers = as_user("anita") | {"Idempotency-Key": "x"}
    assert (await api.post("/tickets/tkt_11007/escalate", json=body, headers=headers)).status_code == 422


async def test_loading_the_demo_tickets_again_keeps_live_ones() -> None:
    live = await create()
    with tenancy.use(ANITA):
        before = {t.ticket_number for t in await public.find_tickets()}
        await public.set_status("tkt_11007", "resolved")
        await load_demo_tickets()
        assert {t.ticket_number for t in await public.find_tickets()} == before
        assert (await public.get_ticket("tkt_11007")).status == "open"
        assert (await public.get_ticket(live.id)).id == live.id
    assert (await create()).ticket_number > live.ticket_number
