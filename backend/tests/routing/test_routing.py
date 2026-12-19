"""Routing with the database: decisions are kept, and new tickets are routed by themselves (M2-10)."""

from typing import Any

import httpx
import pytest
from sqlalchemy import text

from opsdesk.core import db, tenancy
from opsdesk.core.events import relay_once
from opsdesk.core.testing import DEMO_PRINCIPALS, as_user

pytestmark = pytest.mark.usefixtures("demo_world")
JOURNEY_B = {
    "agency_id": "agy_flc",
    "requester_id": "usr_layla_flc",
    "title": "Guest arriving tonight, hotel says no reservation",
    "description": "Please fix this at once.",
    "booking_ref": "TBOH-430115",
    "created_via": "portal",
}


async def create(api: httpx.AsyncClient, user: str = "layla_flc", **changes: Any) -> dict[str, Any]:
    async with db.session() as session:  # events of other tests
        await session.execute(text("DELETE FROM platform.outbox_event"))
    headers = as_user(user) | {"Idempotency-Key": "k"}
    response = await api.post("/tickets", json=JOURNEY_B | changes, headers=headers)
    assert response.status_code == 201, response.text
    return dict(response.json())


async def deliver() -> None:
    while await relay_once():
        pass


async def get(api: httpx.AsyncClient, path: str, user: str = "anita") -> Any:
    return (await api.get(path, headers=as_user(user))).json()


async def test_journey_b_an_urgent_ticket_lands_with_anita_and_says_why(api: httpx.AsyncClient) -> None:
    ticket = await create(api)
    assert ticket["priority"] == "p1"  # the guest checks in today
    await deliver()
    after = await get(api, f"/tickets/{ticket['id']}")
    assert (after["assignee_id"], after["status"], after["queue"]) == ("usr_anita", "open", "desk:middle_east")
    [decision] = await get(api, f"/tickets/{ticket['id']}/routing")
    assert decision["reason_text"].startswith("Middle East desk · P1 · Anita online · Omar offline · ")
    assert decision["factors"]["load"] == 1  # OD-10996
    assert decision["decided_by"]["type"] == "system"
    assert ticket["ticket_number"] in {t["ticket_number"] for t in (await get(api, "/views/mine"))["items"]}


async def test_the_same_event_twice_routes_once(api: httpx.AsyncClient) -> None:
    ticket = await create(api)
    await deliver()
    async with db.session() as session:
        again = "UPDATE platform.outbox_event SET delivered_at = NULL, handled_by = '[]', next_attempt_at = time"
        await session.execute(text(again))
    await deliver()
    assert len(await get(api, f"/tickets/{ticket['id']}/routing")) == 1


async def test_a_ticket_someone_took_first_is_left_alone(api: httpx.AsyncClient) -> None:
    ticket = await create(api)
    await api.post(f"/tickets/{ticket['id']}/assign", json={"assignee_id": "usr_mei"}, headers=as_user("mei"))
    await deliver()
    assert (await get(api, f"/tickets/{ticket['id']}"))["assignee_id"] == "usr_mei"


async def test_the_assistants_tickets_wait_for_its_own_decision(api: httpx.AsyncClient) -> None:
    from opsdesk.cases.public import CreateTicket, create_ticket

    with tenancy.use(DEMO_PRINCIPALS["layla_flc"].as_ai_agent()):
        ticket = await create_ticket(CreateTicket.model_validate(JOURNEY_B | {"created_via": "assistant"}))
    await deliver()
    assert (await get(api, f"/tickets/{ticket.id}"))["assignee_id"] is None


async def test_the_assistant_of_an_agency_is_routed_by_the_same_rules(api: httpx.AsyncClient) -> None:
    from opsdesk.routing.public import route

    ticket = await create(api)
    with tenancy.use(DEMO_PRINCIPALS["layla_flc"].as_ai_agent()):
        assert (await route(ticket["id"])).assignee_id == "usr_anita"


async def test_presence_changes_who_is_chosen(api: httpx.AsyncClient) -> None:
    ticket = await create(api)
    for user, status in (("anita", "away"), ("omar", "online")):
        await api.put("/presence/me", json={"status": status}, headers=as_user(user))
    path = f"/tickets/{ticket['id']}/route"
    decision = (await api.post(path, headers=as_user("anita"))).json()
    assert decision["assignee_id"] == "usr_omar"
    assert "Anita away" in decision["reason_text"]


async def test_decisions_survive_a_restart_oldest_first(api: httpx.AsyncClient) -> None:
    ticket = await create(api)
    path = f"/tickets/{ticket['id']}"
    made = [(await api.post(f"{path}/route", headers=as_user("anita"))).json()["id"]]
    hints = {"hints": {"region": "india"}}
    made.append((await api.post(f"{path}/route", json=hints, headers=as_user("anita"))).json()["id"])
    await db.dispose_engine()
    found = await get(api, f"{path}/routing")
    assert [d["id"] for d in found] == made
    assert found[1]["assignee_id"] == "usr_rahul"


async def test_a_finished_ticket_is_not_routed_and_leaves_no_decision(api: httpx.AsyncClient) -> None:
    path = "/tickets/tkt_10941"
    assert (await api.post(f"{path}/route", headers=as_user("anita"))).status_code == 409
    assert await get(api, f"{path}/routing") == []


async def test_another_agencys_decisions_stay_hidden_in_the_database(api: httpx.AsyncClient) -> None:
    ticket = await create(api)
    await api.post(f"/tickets/{ticket['id']}/route", headers=as_user("anita"))
    for user, expected in (("arjun_bnr", 0), ("layla_flc", 1)):
        with tenancy.use(DEMO_PRINCIPALS[user]):
            async with db.session() as session:
                query = text("SELECT count(*) FROM routing.routing_decision WHERE ticket_id = :id")
                count = await session.scalar(query, {"id": ticket["id"]})
        assert count == expected, user
