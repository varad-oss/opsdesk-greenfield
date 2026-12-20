"""One clock for the demo identities, booking facts and linked ticket history."""

from datetime import datetime
from pathlib import Path

from opsdesk.cases.demo_tickets import TICKETS
from opsdesk.cases.seed import CasesSection
from opsdesk.core.config import get_settings
from opsdesk.core.scenario import Scenario
from opsdesk.core.time import now
from opsdesk.iam.demo_users import AGENCIES, USERS
from opsdesk.seed.scenarios.history import approval_ticket, history
from opsdesk.travel.flagship import flagship_travel


def flagship(t0: datetime | None = None, archive_rows: int = 0) -> Scenario:
    if not 0 <= archive_rows <= 999_999:
        raise ValueError("Archive ticket numbers have six digits. Choose 0 to 999999 rows.")
    start = t0 or now()
    example = approval_ticket()
    travel = flagship_travel(start)
    return Scenario(
        name="flagship",
        t0=start,
        agencies=AGENCIES,
        users=USERS,
        sections={
            "travel": travel.model_dump(mode="json"),
            "cases": CasesSection(tickets=[*TICKETS, example, *history()], archive_rows=archive_rows).model_dump(
                mode="json"
            ),
            "supply": {
                "suppliers": [
                    {
                        "id": i.supplier_id,
                        "name": i.hotel.name,
                        "region": i.hotel.region,
                        "kind": "hotel",
                        "portal_enabled": i.supplier_id != "sup_harbourlight",
                    }
                    for b in travel.bookings
                    if b.agency_id == "agy_mns"
                    for i in b.items
                    if i.hotel
                ],
                "threads": [
                    {
                        "id": "sdc_10988",
                        "ticket_id": "tkt_10988",
                        "participants": ["sup_lotus_bay"],
                        "opened_minutes_ago": 8 * 24 * 60,
                        "sender": "usr_mei",
                        "sender_name": "Mei",
                        "subject": "Refund release · RF-77120",
                        "body": "Please confirm the refund release date for the cancelled stay.",
                        "structured": {
                            "kind": "refund_chase",
                            "booking_ref": "TBOH-415907",
                            "details": {"refund_ref": "RF-77120"},
                        },
                        "reply": "The refund is awaiting release by our accounts team.",
                    },
                    {
                        "id": "sdc_10996",
                        "opened_minutes_ago": 150,
                        "sender": "usr_omar",
                        "sender_name": "Omar",
                        "subject": "Dubai overbooking · room needed tonight",
                        "body": "Please confirm if a room or a nearby alternative is available for tonight.",
                        "ticket_id": "tkt_10996",
                        "participants": ["sup_azure_creek", "tbo_team:hotel-contracting"],
                    },
                ],
            },
            "knowledge": {
                "documents": [
                    path.read_text(encoding="utf-8") for path in sorted((Path(__file__).parents[1] / "kb").glob("*.md"))
                ],
                "rules": {
                    "waiver.force_majeure.airspace": {"evidence_required": True},
                    "waiver.medical": {"evidence_required": True},
                    "refund.sla.days": {"days": 7},
                    "approval.threshold.inr": {"amount": get_settings().approval_threshold_inr},
                    "retention.date_change.same_rate": {"enabled": True},
                    "cancellation.explicit_request_first": {"enabled": True},
                    "reconfirmation.window.days": {"days": 30},
                    "supplier.nudge.min_interval_hours": {"hours": 24},
                },
            },
            "documents": {"fixtures": ["si421_cancellation_notice.pdf", "injected_voucher.pdf"]},
            "transactions": {"approval_example": {"ticket_id": example.id, "booking_ref": example.booking_ref}},
        },
    ).model_copy(deep=True)
