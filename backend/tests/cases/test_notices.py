"""Who is told about a change to a ticket."""

from collections.abc import AsyncIterator

import pytest

from opsdesk.cases import notices, public
from opsdesk.cases.public import CreateTicket, Ticket
from opsdesk.core import db, events, tenancy
from opsdesk.core.pagination import PageParams
from opsdesk.core.testing import DEMO_PRINCIPALS
from opsdesk.core.types import ActorRef
from opsdesk.platform import public as platform

EVERYONE = ("anita", "omar", "mei", "esha", "vikram", "priya_mns", "arjun_bnr")


@pytest.fixture(autouse=True)
async def only_notices(demo_world: None, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    monkeypatch.setattr(events, "_subscriptions", [])
    await settle()
    monkeypatch.setattr(events, "_subscriptions", list(notices.SUBSCRIPTIONS))
    yield
    await settle()


async def settle() -> None:
    while await events.relay_once():
        pass


async def told(ticket: Ticket) -> dict[str, list[tuple[str, str | None]]]:
    """Each person's notifications about the ticket: type and link, oldest first."""
    await settle()
    found = {}
    for name in EVERYONE:
        page = await platform.notification_page(DEMO_PRINCIPALS[name].user_id, PageParams(limit=200))
        mine = [(n.type, n.link) for n in reversed(page.items) if n.data.get("ticket_id") == ticket.id]
        if mine:
            found[name] = mine
    return found


async def raised() -> Ticket:
    with tenancy.use(DEMO_PRINCIPALS["priya_mns"]):
        new = CreateTicket(
            agency_id="agy_mns", requester_id="usr_priya_mns", title="Quiet room", description="x", created_via="portal"
        )
        return await public.create_ticket(new)


async def owned_by(user: str) -> Ticket:
    ticket = await raised()
    with tenancy.use(DEMO_PRINCIPALS[user]):
        return await public.assign(ticket.id, f"usr_{user}")


async def test_the_new_owner_is_told_but_not_when_they_took_it_themselves() -> None:
    ticket = await raised()
    with tenancy.use(DEMO_PRINCIPALS["anita"]):
        await public.assign(ticket.id, "usr_anita")
        assert await told(ticket) == {}
        await public.assign(ticket.id, "usr_mei")
        await public.assign(ticket.id, None)
    assert await told(ticket) == {"mei": [("ticket.assigned", f"/ops/tickets/{ticket.id}")]}


async def test_a_named_manager_is_told_of_an_escalation_and_otherwise_every_manager() -> None:
    named, anyone = await owned_by("anita"), await owned_by("anita")
    with tenancy.use(DEMO_PRINCIPALS["anita"]):
        await public.escalate(named.id, "Stuck", to_user_id="usr_vikram")
        await public.escalate(anyone.id, "Stuck")
    assert await told(named) == {"vikram": [("ticket.escalated", f"/ops/tickets/{named.id}")]}
    assert await told(anyone) == {"esha": [("ticket.escalated", f"/ops/tickets/{anyone.id}")]}


async def test_replies_go_to_the_other_side_and_notes_stay_inside() -> None:
    ticket = await owned_by("anita")
    with tenancy.use(DEMO_PRINCIPALS["priya_mns"]):
        await public.add_message(ticket.id, "public", "Any news?")
    assert await told(ticket) == {"anita": [("ticket.reply", f"/ops/tickets/{ticket.id}")]}
    with tenancy.use(DEMO_PRINCIPALS["omar"]):
        await public.add_message(ticket.id, "internal", "Secret")
    assert "priya_mns" not in await told(ticket)
    with tenancy.use(DEMO_PRINCIPALS["anita"]):
        await public.add_message(ticket.id, "public", "Done")
        await public.set_status(ticket.id, "resolved")
    link = f"/agency/tickets/{ticket.id}"
    assert (await told(ticket))["priya_mns"] == [("ticket.reply", link), ("ticket.resolved", link)]
    assert "arjun_bnr" not in await told(ticket)


@pytest.mark.parametrize(
    ("event", "data", "expected"),
    [
        ("sla.ticket.at_risk", {}, "ticket.at_risk"),
        ("sla.ticket.breached", {}, "ticket.breached"),
        ("supply.side_message.added", {"author_kind": "supplier"}, "ticket.supplier_reply"),
        ("supply.side_message.added", {"author_kind": "user"}, None),
    ],
)
async def test_the_owner_hears_of_deadlines_and_supplier_replies(
    event: str, data: dict[str, str], expected: str | None
) -> None:
    ticket = await owned_by("anita")
    async with db.session() as session:
        actor = ActorRef(type="system", display_name="Test")
        await events.publish(session, event, "x", "agy_mns", actor, {"ticket_id": ticket.id} | data)
    assert await told(ticket) == ({"anita": [(expected, f"/ops/tickets/{ticket.id}")]} if expected else {})


async def test_an_event_delivered_twice_tells_people_once() -> None:
    ticket = await owned_by("anita")
    seen: list[events.EventEnvelope] = []
    stop = events.listen(seen.append)
    with tenancy.use(DEMO_PRINCIPALS["anita"]):
        await public.assign(ticket.id, "usr_mei")
    await settle()
    stop()
    [assigned] = [e for e in seen if e.type == "cases.ticket.assigned" and e.data["assignee_id"] == "usr_mei"]
    with tenancy.use(tenancy.system_principal("agy_mns")):
        await notices.assigned(assigned)
    assert len((await told(ticket))["mei"]) == 1
