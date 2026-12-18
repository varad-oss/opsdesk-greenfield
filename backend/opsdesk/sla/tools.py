"""Agent tools (contract §11.2)."""

from pydantic import BaseModel, ConfigDict

from opsdesk.cases.public import get_ticket
from opsdesk.core.tenancy import STAFF_ROLES, Role
from opsdesk.core.tools import ToolContext, ToolOutput, ToolSpec, guarded
from opsdesk.sla.public import TicketSla

ROLES: frozenset[Role] = STAFF_ROLES | {"agency_user"}


class GetTicketSla(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket_id: str


async def _ticket_sla(_: ToolContext, data: GetTicketSla) -> ToolOutput[TicketSla]:
    ticket = await get_ticket(data.ticket_id)
    return ToolOutput(ticket.sla, f"{ticket.ticket_number}: SLA {ticket.sla.state}")


TOOLS: list[ToolSpec] = [
    ToolSpec(
        name="sla.get_ticket_sla",
        description="When a ticket is due, why, and whether it is at risk or breached.",
        input_model=GetTicketSla,
        output_model=TicketSla,
        side_effect="read",
        allowed_roles=ROLES,
        idempotent=True,
        source_kind="opsdesk_ledger",
        owner="M2",
        handler=guarded(ROLES, _ticket_sla),
    )
]
