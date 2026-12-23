"""Ticket routes: roles, agency isolation, state changes and retries (contract §5.3, §9.1, §13)."""

from typing import Any

import httpx
import pytest
from sqlalchemy import text

from opsdesk.core import db
from opsdesk.core.testing import as_user

pytestmark = pytest.mark.usefixtures("demo_world")


def new_ticket(**changes: Any) -> dict[str, Any]:
    return {
        "agency_id": "agy_mns",
        "requester_id": "usr_priya_mns",
        "title": "Refund not received",
        "description": "Nine days and no refund.",
        "intent_code": "refund_status",
        "booking_ref": "TBOH-415907",
        "created_via": "portal",
    } | changes


async def create(api: httpx.AsyncClient, key: str = "k1", user: str = "priya_mns", **changes: Any) -> Any:
    return await api.post("/tickets", json=new_ticket(**changes), headers=as_user(user) | {"Idempotency-Key": key})


async def test_an_agency_creates_a_ticket_and_reads_it_back(api: httpx.AsyncClient) -> None:
    response = await create(api)
    assert response.status_code == 201, response.text
    ticket = response.json()
    assert (ticket["status"], ticket["priority"], ticket["intent_source"]) == ("new", "p3", "manual")
    assert ticket["created_by"]["id"] == "usr_priya_mns"
    assert (await api.get(f"/tickets/{ticket['id']}", headers=as_user("priya_mns"))).json() == ticket


async def test_the_server_decides_who_asked_and_how(api: httpx.AsyncClient) -> None:
    ticket = (await create(api, requester_id="usr_arjun_bnr", created_via="system")).json()
    assert (ticket["requester_id"], ticket["created_via"]) == ("usr_priya_mns", "portal")


async def test_a_retry_creates_one_ticket(api: httpx.AsyncClient) -> None:
    first, again, other = await create(api, "same"), await create(api, "same"), await create(api, "different")
    assert first.json()["id"] == again.json()["id"] != other.json()["id"]


async def test_the_same_key_from_two_users_is_two_requests(api: httpx.AsyncClient) -> None:
    mine = await create(api, "same")
    theirs = await create(api, "same", "arjun_bnr", agency_id="agy_bnr", booking_ref=None)
    assert (mine.status_code, theirs.status_code) == (201, 201)
    assert mine.json()["id"] != theirs.json()["id"]


async def test_creating_needs_an_idempotency_key(api: httpx.AsyncClient) -> None:
    assert (await api.post("/tickets", json=new_ticket(), headers=as_user("priya_mns"))).status_code == 422


async def test_an_agency_cannot_create_for_another_agency(api: httpx.AsyncClient) -> None:
    assert (await create(api, agency_id="agy_bnr")).status_code == 404
    assert (await create(api, user="sup_azure")).status_code == 403


async def test_another_agency_gets_404_everywhere(api: httpx.AsyncClient) -> None:
    ticket_id = (await create(api)).json()["id"]
    key = {"Idempotency-Key": "x"}
    for headers in (as_user("arjun_bnr"), as_user("sup_azure")):
        for path in ("", "/messages", "/linked", "/timeline"):
            assert (await api.get(f"/tickets/{ticket_id}{path}", headers=headers)).status_code == 404, path
        patched = await api.patch(f"/tickets/{ticket_id}", json={"title": "Mine now"}, headers=headers)
        assert patched.status_code == 404
        body = {"kind": "public", "body": "hello"}
        sent = await api.post(f"/tickets/{ticket_id}/messages", json=body, headers=headers | key)
        assert sent.status_code == 404
    listed = (await api.get("/tickets", params={"limit": 200}, headers=as_user("arjun_bnr"))).json()["items"]
    assert listed and {t["agency_id"] for t in listed} == {"agy_bnr"}
    assert (await api.get("/tickets", headers=as_user("sup_azure"))).json()["items"] == []


async def test_an_agency_cannot_use_staff_actions(api: httpx.AsyncClient) -> None:
    ticket_id = (await create(api)).json()["id"]
    for path, body in (
        ("status", {"to": "open"}),
        ("assign", {"assignee_id": "usr_anita"}),
        ("unassign", None),
        ("escalate", {"reason": "now"}),
        ("route", {}),
    ):
        response = await api.post(
            f"/tickets/{ticket_id}/{path}", json=body, headers=as_user("priya_mns") | {"Idempotency-Key": "a"}
        )
        assert response.status_code == 403, path
    assert (await api.get("/views/triage", headers=as_user("priya_mns"))).status_code == 403


async def test_a_requester_may_edit_only_the_text(api: httpx.AsyncClient) -> None:
    url = f"/tickets/{(await create(api)).json()['id']}"
    assert (await api.patch(url, json={"title": "Kapoor refund"}, headers=as_user("priya_mns"))).json()[
        "title"
    ] == "Kapoor refund"
    assert (await api.patch(url, json={"priority": "p1"}, headers=as_user("priya_mns"))).status_code == 403
    assert (await api.patch(url, json={"priority": "p1"}, headers=as_user("anita"))).json()["priority"] == "p1"


async def test_internal_notes_stay_internal(api: httpx.AsyncClient) -> None:
    url = f"/tickets/{(await create(api)).json()['id']}"
    for n, kind in enumerate(("public", "internal")):
        note = {"kind": kind, "body": f"{kind} text"}
        sent = await api.post(f"{url}/messages", json=note, headers=as_user("anita") | {"Idempotency-Key": str(n)})
        assert sent.status_code == 201
    staff = (await api.get(f"{url}/messages", headers=as_user("anita"))).json()["items"]
    agency = (await api.get(f"{url}/messages", headers=as_user("priya_mns"))).json()["items"]
    assert [m["kind"] for m in staff] == ["public", "internal"]
    assert [m["kind"] for m in agency] == ["public"]
    assert "internal" not in (await api.get(f"{url}/timeline", headers=as_user("priya_mns"))).text
    refused = await api.post(f"{url}/messages", json=note, headers=as_user("priya_mns") | {"Idempotency-Key": "z"})
    assert refused.status_code == 403


async def test_a_retried_message_is_sent_once(api: httpx.AsyncClient) -> None:
    url = f"/tickets/{(await create(api)).json()['id']}/messages"
    for _ in range(2):
        await api.post(
            url, json={"kind": "public", "body": "hi"}, headers=as_user("priya_mns") | {"Idempotency-Key": "m"}
        )
    assert len((await api.get(url, headers=as_user("priya_mns"))).json()["items"]) == 1


async def test_a_status_reason_is_not_shown_to_the_agency(api: httpx.AsyncClient) -> None:
    url = f"/tickets/{(await create(api)).json()['id']}"
    await api.post(f"{url}/status", json={"to": "open", "reason": "supplier is stalling"}, headers=as_user("anita"))
    assert "stalling" in (await api.get(f"{url}/timeline", headers=as_user("anita"))).text
    timeline = await api.get(f"{url}/timeline", headers=as_user("priya_mns"))
    assert "stalling" not in timeline.text
    assert "ticket.status_changed" in timeline.text


async def test_invalid_transitions_are_refused(api: httpx.AsyncClient) -> None:
    url = f"/tickets/{(await create(api)).json()['id']}/status"
    for to in ("closed", "escalated", "new"):
        response = await api.post(url, json={"to": to}, headers=as_user("anita"))
        assert (response.status_code, response.json()["code"]) == (409, "invalid_transition"), to


async def test_an_agency_reply_reopens_a_resolved_ticket(api: httpx.AsyncClient) -> None:
    url = f"/tickets/{(await create(api)).json()['id']}"
    resolved = (await api.post(f"{url}/status", json={"to": "resolved"}, headers=as_user("anita"))).json()
    assert (resolved["status"], resolved["sla"]["state"]) == ("resolved", "met")
    body = {"kind": "public", "body": "Still nothing"}
    await api.post(f"{url}/messages", json=body, headers=as_user("priya_mns") | {"Idempotency-Key": "r"})
    assert (await api.get(url, headers=as_user("priya_mns"))).json()["status"] == "open"


async def test_escalation_is_accepted_then_returned(api: httpx.AsyncClient) -> None:
    ticket_id = (await create(api)).json()["id"]
    key = as_user("anita") | {"Idempotency-Key": "e"}
    body = {"reason": "Supplier silent", "to_user_id": "usr_esha"}
    first = await api.post(f"/tickets/{ticket_id}/escalate", json=body, headers=key)
    again = await api.post(f"/tickets/{ticket_id}/escalate", json=body, headers=key)
    assert first.status_code == 201
    assert first.json() == again.json()
    escalation = first.json()
    assert (await api.get(f"/tickets/{ticket_id}", headers=as_user("anita"))).json()["status"] == "escalated"
    queue = (await api.get("/escalations", params={"state": "open"}, headers=as_user("esha"))).json()["items"]
    assert ticket_id in [e["ticket"]["id"] for e in queue]
    assert (await api.get("/escalations", headers=as_user("anita"))).status_code == 403

    url = f"/escalations/{escalation['id']}"
    assert (await api.post(f"{url}/resolve", json={}, headers=as_user("esha"))).json()["code"] == "invalid_transition"
    assert (await api.post(f"{url}/accept", json={}, headers=as_user("esha"))).json()["state"] == "accepted"
    assert (await api.post(f"{url}/return", json={"note": "Ask again"}, headers=as_user("esha"))).json()[
        "state"
    ] == "returned"
    assert (await api.get(f"/tickets/{ticket_id}", headers=as_user("anita"))).json()["status"] == "open"


async def test_resolving_an_escalation_resolves_the_ticket(api: httpx.AsyncClient) -> None:
    item = (await api.get("/escalations", params={"state": "open"}, headers=as_user("esha"))).json()["items"][0]
    for step in ("accept", "resolve"):
        assert (await api.post(f"/escalations/{item['id']}/{step}", headers=as_user("esha"))).status_code == 200
    ticket = (await api.get(f"/tickets/{item['ticket_id']}", headers=as_user("esha"))).json()
    assert (ticket["status"], ticket["escalation"]["state"]) == ("resolved", "resolved")


async def test_tickets_on_the_same_booking_are_linked(api: httpx.AsyncClient) -> None:
    ticket = (await create(api)).json()
    linked = (await api.get(f"/tickets/{ticket['id']}/linked", headers=as_user("priya_mns"))).json()
    assert {"OD-10941", "OD-10988"} <= {entry["ticket"]["ticket_number"] for entry in linked}
    assert {entry["link"]["reason"] for entry in linked} == {"same_booking"}
    assert ticket["linked_count"] == len(linked)


async def test_filters_and_paging(api: httpx.AsyncClient) -> None:
    found = await api.get("/tickets", params={"booking_ref": "TBOH-415907"}, headers=as_user("anita"))
    assert [t["ticket_number"] for t in found.json()["items"]] == ["OD-10988", "OD-10941"]
    found = await api.get("/tickets", params={"q": "od-10988"}, headers=as_user("anita"))
    assert len(found.json()["items"]) == 1

    everything = (await api.get("/tickets", params={"limit": 200}, headers=as_user("anita"))).json()["items"]
    seen, cursor = [], None
    while True:
        params = {"limit": "3"} | ({"cursor": cursor} if cursor else {})
        page = (await api.get("/tickets", params=params, headers=as_user("anita"))).json()
        seen += page["items"]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert [t["id"] for t in seen] == [t["id"] for t in everything]


@pytest.mark.parametrize(
    ("view", "expected"),
    [
        ("at_risk", {"OD-11002", "OD-11007", "OD-11011"}),
        ("escalations", {"OD-10972", "OD-10979"}),
        ("mine", {"OD-10996"}),
        ("linked:tkt_10988", {"OD-10941"}),
        ("region:middle_east", {"OD-10996"}),
        ("intent:refund_status", {"OD-10988"}),
    ],
)
async def test_views_hold_the_demo_tickets(api: httpx.AsyncClient, view: str, expected: set[str]) -> None:
    page = (await api.get(f"/views/{view}", headers=as_user("anita"))).json()
    assert expected <= {t["ticket_number"] for t in page["items"]}


async def test_unknown_views_are_refused(api: httpx.AsyncClient) -> None:
    for view in ("everything", "region:mars", "intent:nope"):
        assert (await api.get(f"/views/{view}", headers=as_user("anita"))).status_code == 422, view


async def test_intents_are_the_frozen_taxonomy(api: httpx.AsyncClient) -> None:
    codes = [i["code"] for i in (await api.get("/intents", headers=as_user("priya_mns"))).json()]
    assert len(codes) == 18
    assert {"cancellation_waiver", "disruption_advisory", "other"} <= set(codes)
    text = {"text": "Where is the refund for this booking?"}
    best = (await api.post("/intents/suggest", json=text, headers=as_user("priya_mns"))).json()[0]
    assert best["code"] == "refund_status"
    assert best["rationale"]


async def test_routing_assigns_with_a_reason(api: httpx.AsyncClient) -> None:
    ticket = (await create(api, user="layla_flc", agency_id="agy_flc", booking_ref="TBOH-430115")).json()
    assert ticket["region"] == "middle_east"
    decision = (await api.post(f"/tickets/{ticket['id']}/route", headers=as_user("anita"))).json()
    assert decision["assignee_id"] == "usr_anita"
    assert "Middle East" in decision["reason_text"]
    after = (await api.get(f"/tickets/{ticket['id']}", headers=as_user("anita"))).json()
    assert (after["assignee_id"], after["status"]) == ("usr_anita", "open")
    history = (await api.get(f"/tickets/{ticket['id']}/routing", headers=as_user("anita"))).json()
    assert [d["id"] for d in history] == [decision["id"]]
    unassigned = (await api.post(f"/tickets/{ticket['id']}/unassign", headers=as_user("anita"))).json()
    assert unassigned["assignee_id"] is None


async def escalate(api: httpx.AsyncClient, ticket_id: str, **body: Any) -> dict[str, Any]:
    headers = as_user("anita") | {"Idempotency-Key": f"esc-{ticket_id}"}
    response = await api.post(f"/tickets/{ticket_id}/escalate", json={"reason": "No answer"} | body, headers=headers)
    assert response.status_code == 201, response.text
    return dict(response.json())


@pytest.mark.parametrize("to_user_id", ["usr_esha", None])
async def test_escalating_hands_the_ticket_over(api: httpx.AsyncClient, to_user_id: str | None) -> None:
    ticket_id = (await create(api)).json()["id"]
    await api.post(f"/tickets/{ticket_id}/assign", json={"assignee_id": "usr_anita"}, headers=as_user("anita"))
    await escalate(api, ticket_id, to_user_id=to_user_id)
    ticket = (await api.get(f"/tickets/{ticket_id}", headers=as_user("anita"))).json()
    assert (ticket["assignee_id"], ticket["queue"]) == (to_user_id, "escalations")


async def test_accepting_an_escalation_tells_open_screens(api: httpx.AsyncClient) -> None:
    ticket_id = (await create(api)).json()["id"]
    escalation = await escalate(api, ticket_id)
    await api.post(f"/escalations/{escalation['id']}/accept", headers=as_user("esha"))
    query = "SELECT data FROM platform.outbox_event WHERE subject = :id AND type = 'cases.ticket.updated'"
    async with db.session() as session:
        found = (await session.scalars(text(query), {"id": ticket_id})).all()
    assert {"ticket_id": ticket_id, "changed": ["assignee_id", "escalation"]} in found


async def test_the_seeded_escalations_have_been_handed_over(api: httpx.AsyncClient) -> None:
    items = (await api.get("/escalations", headers=as_user("esha"))).json()["items"]
    people = {(i["from_user_id"], i["to_user_id"], i["ticket"]["assignee_id"]) for i in items}
    assert people == {("usr_mei", "usr_esha", "usr_esha"), ("usr_omar", "usr_esha", "usr_esha")}


async def whole_view(api: httpx.AsyncClient, view: str, user: str = "anita", finished: bool = False) -> list[Any]:
    found, cursor = [], None
    while True:
        params = {"limit": "200"} | ({"cursor": cursor} if cursor else {}) | ({"finished": "true"} if finished else {})
        page = (await api.get(f"/views/{view}", params=params, headers=as_user(user))).json()
        found += page["items"]
        cursor = page["next_cursor"]
        if cursor is None:
            return found


async def every_ticket(api: httpx.AsyncClient, user: str = "anita") -> list[Any]:
    everything, cursor = [], None
    while True:
        params = {"limit": "200"} | ({"cursor": cursor} if cursor else {})
        page = (await api.get("/tickets", params=params, headers=as_user(user))).json()
        everything += page["items"]
        cursor = page["next_cursor"]
        if cursor is None:
            return everything


async def unfinished(api: httpx.AsyncClient, user: str = "anita") -> set[str]:
    everything, cursor = [], None
    while True:
        params = {"limit": "200"} | ({"cursor": cursor} if cursor else {})
        page = (await api.get("/tickets", params=params, headers=as_user(user))).json()
        everything += page["items"]
        cursor = page["next_cursor"]
        if cursor is None:
            return {t["id"] for t in everything if t["status"] not in ("resolved", "closed")}


async def test_the_all_view_holds_every_unfinished_ticket(api: httpx.AsyncClient) -> None:
    expected = await unfinished(api)
    assert expected
    assert {t["id"] for t in await whole_view(api, "all")} == expected


async def test_global_is_every_region(api: httpx.AsyncClient) -> None:
    """No agency or hotel is in the region "global", so a global view of that region alone would always be empty."""
    no_region = (await create(api, "global", booking_ref=None)).json()
    assert no_region["region"] is None
    found = {t["id"] for t in await whole_view(api, "region:global")}
    assert found == await unfinished(api)
    assert no_region["id"] in found
    assert {"OD-10996", "OD-10988"} <= {t["ticket_number"] for t in await whole_view(api, "region:global")}


async def test_view_counts_match_the_views(api: httpx.AsyncClient) -> None:
    await create(api, "global", booking_ref=None)
    response = await api.get("/views", headers=as_user("anita"))
    assert response.status_code == 200, response.text
    counts = {c["view"]: c["count"] for c in response.json()}
    regions = ["india", "middle_east", "southeast_asia", "europe"]
    codes = [i["code"] for i in (await api.get("/intents", headers=as_user("anita"))).json()]
    expected = ["all", *(f"region:{r}" for r in regions), "region:global", *(f"intent:{c}" for c in codes)]
    assert list(counts) == expected
    everything = len(await unfinished(api))
    assert counts["all"] == counts["region:global"] == everything == sum(counts[f"intent:{c}"] for c in codes)
    assert sum(counts[f"region:{r}"] for r in regions) == everything - 1  # the ticket with no region
    for view in ("region:southeast_asia", "region:europe", "intent:refund_status", "intent:other", "all"):
        assert counts[view] == len(await whole_view(api, view)), view


async def test_only_staff_read_view_counts(api: httpx.AsyncClient) -> None:
    for user in ("priya_mns", "sup_azure"):
        assert (await api.get("/views", headers=as_user(user))).status_code == 403, user


async def test_browse_can_include_resolved_and_closed_tickets(api: httpx.AsyncClient) -> None:
    everything = await every_ticket(api)
    finished = {t["id"] for t in everything if t["status"] in ("resolved", "closed")}
    assert finished, "the demo has resolved tickets"
    assert {t["id"] for t in await whole_view(api, "all", finished=True)} == {t["id"] for t in everything}
    refunds = {t["id"] for t in everything if t["intent_code"] == "refund_status"}
    assert {t["id"] for t in await whole_view(api, "intent:refund_status", finished=True)} == refunds
    # Without the switch, Browse still lists unfinished tickets only.
    assert not finished & {t["id"] for t in await whole_view(api, "all")}


async def test_counts_with_resolved_and_closed_tickets_match_the_views(api: httpx.AsyncClient) -> None:
    response = await api.get("/views", params={"finished": "true"}, headers=as_user("anita"))
    assert response.status_code == 200, response.text
    counts = {c["view"]: c["count"] for c in response.json()}
    assert counts["all"] == counts["region:global"] == len(await every_ticket(api))
    for view in ("region:southeast_asia", "intent:refund_status", "intent:cancellation"):
        assert counts[view] == len(await whole_view(api, view, finished=True)), view


async def test_queues_stay_unfinished_whatever_the_switch(api: httpx.AsyncClient) -> None:
    for view in ("triage", "escalations", "at_risk"):
        statuses = {t["status"] for t in await whole_view(api, view, user="esha", finished=True)}
        assert not statuses & {"resolved", "closed"}, view
