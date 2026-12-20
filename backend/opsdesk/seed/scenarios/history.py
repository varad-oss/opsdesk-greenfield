"""Two comparable weeks of synthetic, resolved work in the live ticket table."""

from opsdesk.cases.seed import MessageSeed, TicketSeed
from opsdesk.core.tenancy import Region

# Fixed numbers below the eight demo tickets, outside the live ticket sequence.
THEMES = (
    (
        "refund delay",
        "refund_status",
        ("Refund still pending", "Wallet credit overdue", "Hotel refund not received"),
        "The supplier released the outstanding refund.",
    ),
    (
        "airspace disruption",
        "disruption_advisory",
        (
            "Flight diversion delayed arrival",
            "Restricted airspace affected check-in",
            "Arrival moved after flight suspension",
        ),
        "The hotel accepted the revised arrival date.",
    ),
    (
        "name correction",
        "amendment_name",
        ("Correct the traveller surname", "Fix a passport spelling mismatch", "Update guest name on voucher"),
        "The hotel confirmed the corrected spelling.",
    ),
    (
        "overbooking",
        "overbooking_relocation",
        ("Booked room unavailable", "Hotel full on arrival", "Need a replacement for an oversold room"),
        "The guest accepted a comparable room nearby.",
    ),
)
DESKS: tuple[tuple[str, str, Region, str], ...] = (
    ("agy_mns", "usr_priya_mns", "india", "usr_rahul"),
    ("agy_flc", "usr_layla_flc", "middle_east", "usr_anita"),
    ("agy_bnr", "usr_arjun_bnr", "middle_east", "usr_omar"),
    ("agy_mrl", "usr_wei_mrl", "southeast_asia", "usr_mei"),
)


def history() -> list[TicketSeed]:
    """Give each theme a distinct weekly trend and rotate requesters within every theme."""
    tickets: list[TicketSeed] = []
    for week, counts in enumerate(((24, 18, 12, 6), (12, 6, 18, 24))):
        for index, ((label, intent, subjects, resolution), count) in enumerate(zip(THEMES, counts, strict=True)):
            for n in range(count):
                agency, requester, region, agent = DESKS[(index + n + week) % len(DESKS)]
                number = 10300 + len(tickets)
                subject = subjects[n % len(subjects)]
                # Leave room for the staff reply and the Cases two-hour resolution offset.
                created = -(week * 7 * 1440 + 240 + n * (6 * 1440 // count) + index * 13)
                tickets.append(
                    TicketSeed(
                        id=f"tkt_{number}",
                        ticket_number=f"OD-{number}",
                        agency_id=agency,
                        requester_id=requester,
                        title=f"{subject} · stay {number}",
                        description=f"{subject} for group {number}.",
                        intent_code=intent,
                        status="resolved",
                        priority="p3",
                        region=region,
                        assignee_id=agent,
                        created_offset_min=created,
                        theme_labels=[label],
                        messages=[
                            MessageSeed(kind="public", author_id=agent, body=resolution, offset_min=created + 45)
                        ],
                    )
                )
    return tickets


def approval_ticket() -> TicketSeed:
    return TicketSeed(
        id="tkt_10890",
        ticket_number="OD-10890",
        agency_id="agy_mrl",
        requester_id="usr_wei_mrl",
        title="Approve the Singapore hotel refund",
        description="The agency requested a full refund before the deadline.",
        booking_ref="TBOH-460000",
        intent_code="cancellation",
        status="pending",
        priority="p3",
        assignee_id="usr_mei",
        created_offset_min=-18,
        messages=[
            MessageSeed(
                kind="public",
                author_id="usr_wei_mrl",
                offset_min=-12,
                body="Please cancel TBOH-460000 only if all INR 60,000 can be refunded with no charge.",
            )
        ],
    )
