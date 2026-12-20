"""Exercise the same seed hooks and admin reset used by the flagship rehearsal."""

from collections import Counter
from datetime import timedelta
from time import perf_counter
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from opsdesk.cases import public as cases
from opsdesk.core import tenancy
from opsdesk.core.testing import DEMO_PRINCIPALS, T0, as_user
from opsdesk.seed.scenarios.flagship import flagship
from opsdesk.seed.seed import load
from opsdesk.travel import public as travel


def test_live_history_is_balanced_and_has_stable_identifiers():
    tickets = flagship(T0).sections["cases"]["tickets"]
    history = [ticket for ticket in tickets if 10300 <= int(ticket["ticket_number"][3:]) < 10420]
    assert len(tickets) == len({t["id"] for t in tickets}) == len({t["ticket_number"] for t in tickets}) == 129
    assert len(history) == 120
    # The agency workspace must still identify the active Dubai incident unambiguously.
    layla = [t for t in tickets if t["requester_id"] == "usr_layla_flc"]
    assert [t["id"] for t in layla if "Airspace closure" in t["title"]] == ["tkt_11007"]
    for ticket in history:
        assert ticket["status"] == "resolved"
        assert ticket["created_offset_min"] < ticket["messages"][0]["offset_min"] < -120
    for label in ("refund delay", "airspace disruption", "name correction", "overbooking"):
        themed = [t for t in history if t["theme_labels"] == [label]]
        assert {t["agency_id"] for t in themed} == {"agy_mns", "agy_flc", "agy_mrl", "agy_bnr"}
        assert {t["created_offset_min"] < -7 * 1440 for t in themed} == {True, False}
    with pytest.raises(ValueError):
        flagship(T0, -1)


async def test_flagship_journey_preconditions(api, frozen_clock):
    await load(flagship(frozen_clock), reset=True)
    with tenancy.use(DEMO_PRINCIPALS["anita"]):
        # A. The refund and original cancellation belong to the same stay.
        prior = [await cases.get_ticket(ticket) for ticket in ("tkt_10941", "tkt_10988")]
        assert {t.booking_ref for t in prior} == {"TBOH-415907"}
        assert {t.intent_code for t in prior} == {"cancellation", "refund_status"}
        (refund,) = await travel.get_refunds(refund_ref="RF-77120")
        assert refund.status == "pending_supplier" and refund.amount.amount_minor == 4_275_000
        assert refund.history[0].at == frozen_clock - timedelta(days=9)

        # B. The live ticket must see a same-day Dubai check-in, independent of the approval rehearsal.
        booking = await travel.get_booking("TBOH-430115")
        assert booking.agency_id == "agy_flc" and not booking.open_operations
        item = booking.items[0]
        assert item.check_in == frozen_clock.astimezone(ZoneInfo("Asia/Dubai")).date()
        assert item.hotel.region == "middle_east"
        presence = {u.id: u.presence for u in flagship(frozen_clock).users}
        assert presence["usr_anita"] == "online" and presence["usr_omar"] == "offline"

        # C. Ownership changed, while the original thread and both recipients stayed in place.
        current = await cases.get_ticket("tkt_10996")
        assert current.assignee_id == "usr_anita"
        response = await api.get("/supply/side-conversations?ticket_id=tkt_10996", headers=as_user("anita"))
        assert response.status_code == 200
        (thread,) = response.json()
        assert thread["status"] == "awaiting_reply" and thread["created_by"]["id"] == "usr_omar"
        assert {p["ref"] for p in thread["participants"]} == {"sup_azure_creek", "tbo_team:hotel-contracting"}

        # D. Exercise the live SLA calculator, including the free cancellation deadline override.
        for number in ("11002", "11007", "11011"):
            ticket = await cases.get_ticket("tkt_" + number)
            assert ticket.sla.state == "at_risk", (number, ticket.sla)
            if number == "11002":
                assert ticket.sla.due_reason == "lcd" and ticket.sla.minutes_remaining == 60
        for number in ("10972", "10979"):
            ticket = await cases.get_ticket("tkt_" + number)
            assert ticket.escalation.state == "open" and ticket.escalation.to_user_id == "usr_esha"

    # E. Both reporting periods have live case activity and the four named themes.
    week = timedelta(days=7)
    with tenancy.use(DEMO_PRINCIPALS["vikram"]):
        activity = {a.theme_id: a for a in await cases.theme_activity(frozen_clock - week, week)}
        for label, this_week, previous in (
            ("refund delay", 24, 12),
            ("airspace disruption", 18, 6),
            ("name correction", 12, 18),
            ("overbooking", 6, 24),
        ):
            theme = activity[cases.theme_id(label)]
            assert theme.tickets >= this_week and theme.tickets_before >= previous


async def test_archive_survives_refresh_and_approval_is_fresh(api, owner_session, frozen_clock):
    archive = text("""
        SELECT agency_id, count(*), min(created_at), max(created_at), count(distinct ticket_number)
        FROM cases.ticket_archive WHERE id LIKE 'tkt_archive_%' GROUP BY agency_id ORDER BY agency_id
    """)
    await load(flagship(frozen_clock, archive_rows=60_000), reset=True)
    before = (await owner_session.execute(archive)).all()
    assert len(before) == 4
    assert all(
        count == unique == 15_000 and latest < frozen_clock - timedelta(days=540)
        for _, count, _, latest, unique in before
    )

    async def pending():
        response = await api.get("/transactions/approvals", headers=as_user("esha"))
        assert response.status_code == 200, response.text
        (example,) = [item for item in response.json()["items"] if item["operation"]["ticket_id"] == "tkt_10890"]
        op = example["operation"]
        assert op["state"] == "awaiting_approval" and op["attempts"] == 0
        assert op["booking_ref"] == "TBOH-460000" and op["consent_id"]
        assert op["quote"]["breakdown"]["refund"]["amount_minor"] == 6_000_000
        return example["id"]

    first = await pending()
    result = await api.post(
        f"/transactions/approvals/{first}/approve",
        headers=as_user("esha"),
        json={"note": "Full refund verified against the agency request."},
    )
    assert result.status_code == 200 and result.json()["state"] == "approved"
    started = perf_counter()
    response = await api.post("/demo/reset", headers=as_user("admin"), json={"scenario": "flagship"})
    elapsed = perf_counter() - started
    assert response.status_code == 200, response.text
    print(f"Admin reset with 60,000 archived tickets: {elapsed:.3f}s")
    assert elapsed < 20
    assert await pending() != first
    assert (await owner_session.execute(archive)).all() == before
    with tenancy.use(DEMO_PRINCIPALS["vikram"]):
        archived: Counter[str] = Counter()
        async for chunk in cases.export_tickets(cases.TicketFilters()):
            archived.update(row["agency_id"] for row in chunk if row["id"].startswith("tkt_archive_"))
    assert archived == {row.agency_id: 15_000 for row in before}
