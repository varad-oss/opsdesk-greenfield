"""One clock for the demo identities, booking facts and linked ticket history."""

from datetime import datetime

from opsdesk.cases.demo_tickets import TICKETS
from opsdesk.cases.seed import CasesSection
from opsdesk.core.config import get_settings
from opsdesk.core.scenario import Scenario
from opsdesk.core.time import now
from opsdesk.iam.demo_users import AGENCIES, USERS
from opsdesk.travel.flagship import flagship_travel


def flagship(t0: datetime | None = None, archive_rows: int = 0) -> Scenario:
    start = t0 or now()
    travel = flagship_travel(start)
    return Scenario(
        name="flagship",
        t0=start,
        agencies=AGENCIES,
        users=USERS,
        sections={
            "travel": travel.model_dump(mode="json"),
            "cases": CasesSection(tickets=TICKETS, archive_rows=archive_rows).model_dump(mode="json"),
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
                    {"id": "sdc_10988", "ticket_id": "tkt_10988", "participants": ["sup_lotus_bay"]},
                    {
                        "id": "sdc_10996",
                        "ticket_id": "tkt_10996",
                        "participants": ["sup_azure_creek", "tbo_team:hotel-contracting"],
                    },
                ],
            },
            "knowledge": {
                "rules": {
                    "waiver.force_majeure.airspace": {"evidence_required": True},
                    "waiver.medical": {"evidence_required": True},
                    "refund.sla.days": {"days": 7},
                    "approval.threshold.inr": {"amount": get_settings().approval_threshold_inr},
                    "retention.date_change.same_rate": {"enabled": True},
                    "cancellation.explicit_request_first": {"enabled": True},
                    "reconfirmation.window.days": {"days": 30},
                    "supplier.nudge.min_interval_hours": {"hours": 24},
                }
            },
            "documents": {"fixtures": ["si421_cancellation_notice.pdf", "injected_voucher.pdf"]},
            "transactions": {},
        },
    ).model_copy(deep=True)
