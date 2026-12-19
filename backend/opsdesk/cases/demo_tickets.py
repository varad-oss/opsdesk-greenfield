"""The tickets contract §16.2 and §16.3 name, and `python -m opsdesk.cases.demo_tickets` to load only them.

M3's scenario (M3-13) brings the full set and replaces these, matched by id or ticket number.
"""

import argparse
import asyncio

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from opsdesk.cases.seed import CasesSection, MessageSeed, TicketSeed, seed
from opsdesk.core.config import get_settings
from opsdesk.core.scenario import Scenario, SeedContext
from opsdesk.core.time import now

DAY = 24 * 60


def _note(author_id: str, body: str, offset_min: int) -> MessageSeed:
    return MessageSeed(kind="internal", author_id=author_id, body=body, offset_min=offset_min)


TICKETS = [
    TicketSeed(
        id="tkt_10941", ticket_number="OD-10941", agency_id="agy_mns", requester_id="usr_priya_mns",
        title="Cancel Lotus Bay for the Kapoor family", description="Please cancel the Phuket stay.",
        intent_code="cancellation", priority="p3", status="resolved", booking_ref="TBOH-415907",
        assignee_id="usr_mei", created_offset_min=-8 * DAY,
    ),
    TicketSeed(
        id="tkt_10972", ticket_number="OD-10972", agency_id="agy_mrl", requester_id="usr_wei_mrl",
        title="Guest charged twice for one room", description="The card shows two payments for one booking.",
        intent_code="payment_issue", priority="p2", status="escalated", region="southeast_asia",
        assignee_id="usr_mei", created_offset_min=-30 * 60, escalate_to="usr_esha",
        messages=[_note("usr_mei", "The gateway refuses to reverse the second charge.", -120)],
    ),
    TicketSeed(
        id="tkt_10979", ticket_number="OD-10979", agency_id="agy_bnr", requester_id="usr_arjun_bnr",
        title="Hotel refuses a confirmed early check-in", description="Early check-in was confirmed in writing.",
        intent_code="supplier_complaint", priority="p2", status="escalated", region="middle_east",
        assignee_id="usr_omar", created_offset_min=-26 * 60, escalate_to="usr_esha",
        messages=[_note("usr_omar", "The supplier has not answered for a day.", -120)],
    ),
    TicketSeed(
        id="tkt_10988", ticket_number="OD-10988", agency_id="agy_mns", requester_id="usr_priya_mns",
        title="Kapoor refund has not arrived", description="The Phuket booking is cancelled but no refund came.",
        intent_code="refund_status", priority="p3", status="pending", booking_ref="TBOH-415907",
        assignee_id="usr_mei", created_offset_min=-4 * DAY, theme_labels=["refund delay"],
    ),
    TicketSeed(
        id="tkt_10996", ticket_number="OD-10996", agency_id="agy_flc", requester_id="usr_layla_flc",
        title="Dubai hotel is overbooked for tonight", description="The hotel says it has no room for our guest.",
        intent_code="overbooking_relocation", priority="p2", status="open", region="middle_east",
        assignee_id="usr_anita", transferred_from="usr_omar", created_offset_min=-3 * 60,
        theme_labels=["overbooking"],
    ),
    TicketSeed(
        id="tkt_11002", ticket_number="OD-11002", agency_id="agy_bnr", requester_id="usr_arjun_bnr",
        title="Cancel before the free deadline passes", description="Please cancel while it is still free.",
        intent_code="cancellation", priority="p2", status="open", region="india", assignee_id="usr_rahul",
        created_offset_min=-60, lcd_offset_min=180,
    ),
    TicketSeed(
        id="tkt_11007", ticket_number="OD-11007", agency_id="agy_flc", requester_id="usr_layla_flc",
        title="Airspace closure: guests cannot reach Dubai", description="Their flight cannot land today.",
        intent_code="disruption_advisory", priority="p1", status="open", region="middle_east",
        created_offset_min=-95, theme_labels=["airspace disruption"],
    ),
    TicketSeed(
        id="tkt_11011", ticket_number="OD-11011", agency_id="agy_mrl", requester_id="usr_wei_mrl",
        title="Correct a passenger surname", description="The surname has one wrong letter.",
        intent_code="amendment_name", priority="p3", status="open", region="southeast_asia",
        assignee_id="usr_mei", created_offset_min=-21 * 60, theme_labels=["name correction"],
    ),
]  # fmt: skip


async def load(archive_rows: int = 0) -> None:
    section = CasesSection(tickets=TICKETS, archive_rows=archive_rows).model_dump()
    scenario = Scenario(name="demo-tickets", t0=now(), agencies=[], users=[], sections={"cases": section})
    engine = create_async_engine(get_settings().database_admin_url, poolclass=NullPool)
    async with AsyncSession(engine) as session, session.begin():
        await seed(SeedContext(session=session, now=scenario.t0), scenario)
    await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="opsdesk.cases.demo_tickets")
    parser.add_argument("--archive-rows", type=int, default=0, help="also make this many archived tickets")
    asyncio.run(load(parser.parse_args().archive_rows))
    print(f"cases: {len(TICKETS)} demo tickets are ready")
