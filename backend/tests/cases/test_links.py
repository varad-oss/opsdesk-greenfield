"""Linked tickets: what links them, and how probable duplicates are found (M2-08)."""

import asyncio
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import text

from opsdesk.cases import duplicates, public, service
from opsdesk.cases.public import CreateTicket, LinkedTicket, Ticket
from opsdesk.cases.schemas import TicketPatch
from opsdesk.core import db, tenancy
from opsdesk.core.events import relay_once
from opsdesk.core.jobs import run_next_job
from opsdesk.core.pagination import PageParams
from opsdesk.core.tenancy import Principal
from opsdesk.core.testing import DEMO_PRINCIPALS
from opsdesk.core.time import frozen, now

pytestmark = pytest.mark.usefixtures("demo_world")
PRIYA, ARJUN, ANITA = (DEMO_PRINCIPALS[name] for name in ("priya_mns", "arjun_bnr", "anita"))
TEXT = {"title": "Cot needed", "description": "The guests travel with a baby and need a cot."}


async def create(principal: Principal = PRIYA, **changes: Any) -> Ticket:
    fields = {
        "agency_id": principal.agency_id,
        "requester_id": principal.user_id,
        "created_via": "portal",
    }
    with tenancy.use(principal):
        return await public.create_ticket(CreateTicket.model_validate(fields | TEXT | changes))


async def check(ticket: Ticket) -> None:
    with tenancy.use(tenancy.system_principal(ticket.agency_id)):
        await duplicates.find(ticket.id)


async def links(ticket: Ticket, principal: Principal = PRIYA) -> dict[str, tuple[str, float]]:
    with tenancy.use(principal):
        found: list[LinkedTicket] = await service.linked(ticket.id)
        assert (await public.get_ticket(ticket.id)).linked_count == len(found)
    return {entry.ticket.id: (entry.link.reason, round(entry.link.score, 2)) for entry in found}


async def test_two_tickets_with_the_same_text_are_probable_duplicates() -> None:
    first, second = await create(), await create(title="cot needed!")
    assert await links(second) == {}
    await check(second)
    assert await links(second) == {first.id: ("duplicate", 1.0)}
    assert await links(first) == {second.id: ("duplicate", 1.0)}  # from either side
    with tenancy.use(ANITA):
        page = await service.view(f"linked:{second.id}", PageParams())
    assert [t.id for t in page.items] == [first.id]


async def test_a_duplicate_is_the_first_reason_to_show() -> None:
    first = await create(booking_ref="TBOH-415907")
    second = await create(booking_ref="TBOH-415907")
    await check(second)
    assert await links(second) == {
        first.id: ("duplicate", 1.0),
        "tkt_10941": ("same_booking", 1.0),
        "tkt_10988": ("same_booking", 1.0),
    }
    with tenancy.use(PRIYA):
        assert [entry.ticket.id for entry in await service.linked(second.id)] == [first.id, "tkt_10988", "tkt_10941"]


@pytest.mark.parametrize(
    "changes",
    [
        {"title": "Airport pickup", "description": "Please arrange a car from the airport."},
        {"booking_ref": "TBOH-418230"},  # the same request for another booking is another request
    ],
)
async def test_different_requests_are_not_duplicates(changes: dict[str, Any]) -> None:
    await create(booking_ref="TBOH-415907", intent_code="special_request")
    second = await create(**changes)
    await check(second)
    assert not [reason for reason, _ in (await links(second)).values() if reason == "duplicate"]


async def test_issues_from_one_message_are_a_group_and_not_duplicates() -> None:
    first, second = await create(case_group_id="ses_demo01"), await create(case_group_id="ses_demo01")
    await check(second)
    assert await links(second) == {first.id: ("case_group", 1.0)}


async def test_old_tickets_and_other_agencies_are_left_out() -> None:
    await create(ARJUN)
    with frozen(now() - timedelta(days=31)):
        await create()
    ticket = await create()
    await check(ticket)
    assert await links(ticket) == {}


async def test_a_changed_text_is_compared_again() -> None:
    first, second = await create(), await create()
    await check(second)
    with tenancy.use(PRIYA):
        changed = TicketPatch(title="Airport pickup", description="Please arrange a car from the airport.")
        await service.update_ticket(second.id, changed)
    await check(second)
    assert await links(first) == {}


async def test_simultaneous_twins_find_each_other() -> None:
    first, second = await asyncio.gather(create(), create())
    await asyncio.gather(check(first), check(second))
    assert await links(first) == {second.id: ("duplicate", 1.0)}


async def events_of(ticket: Ticket, type: str) -> int:
    query = text("SELECT count(*) FROM platform.outbox_event WHERE subject = :id AND type = :type")
    with tenancy.use(ANITA):
        async with db.session() as session:
            return int((await session.execute(query, {"id": ticket.id, "type": type})).scalar_one())


async def test_open_screens_hear_of_new_links_once() -> None:
    first, second = await create(), await create()
    await check(second)
    await check(second)
    assert [await events_of(t, "cases.ticket.updated") for t in (first, second)] == [1, 1]


@pytest.fixture
def running_app() -> Iterator[None]:
    from opsdesk.main import create_app

    create_app()  # registers the subscriptions and the jobs
    yield


async def test_creating_a_ticket_starts_the_search(running_app: None) -> None:
    async with db.session() as session:
        await session.execute(text("DELETE FROM platform.outbox_event"))
        await session.execute(text("DELETE FROM platform.job"))
    first, second = await create(), await create()
    while await relay_once():
        pass
    while await run_next_job():
        pass
    assert await links(second) == {first.id: ("duplicate", 1.0)}
