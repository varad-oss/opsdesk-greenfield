"""HTTP routes, mounted under /api/v1 (contract §9.1, §9.2). Streaming from a database cursor is M2-14."""

import csv
import io
from collections.abc import Iterable, Iterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from opsdesk.cases.public import Ticket, TicketFilters, find_tickets
from opsdesk.core.deps import require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES
from opsdesk.core.tenancy import STAFF_ROLES, Principal

router = APIRouter(tags=["exports"], responses=PROBLEM_RESPONSES)
Staff = Annotated[Principal, Depends(require_roles(*STAFF_ROLES))]
Filters = Annotated[TicketFilters, Query()]
COLUMNS = (
    "ticket_number", "id", "agency_id", "requester_id", "title", "intent_code", "priority", "status", "booking_ref",
    "region", "assignee_id", "queue", "created_via", "sla_state", "sla_due_at", "created_at", "updated_at",
)  # fmt: skip


async def _tickets(principal: Principal, filters: TicketFilters) -> list[Ticket]:
    if principal.role == "ops_agent":
        if filters.assignee_id not in (None, principal.user_id):
            return []
        filters = filters.model_copy(update={"assignee_id": principal.user_id})
    return await find_tickets(filters)


def _cell(value: Any) -> Any:
    """Spreadsheets run text that starts like a formula, and agencies write the titles."""
    return f"'{value}" if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


def _csv(tickets: Iterable[Ticket]) -> Iterator[str]:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(COLUMNS)
    for ticket in tickets:
        row = ticket.model_dump(mode="json")
        row |= {"sla_state": row["sla"]["state"], "sla_due_at": row["sla"]["resolution_due_at"]}
        writer.writerow([_cell(row[column]) for column in COLUMNS])
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate()
    yield buffer.getvalue()


def _download(content: Iterator[str], media_type: str, name: str) -> StreamingResponse:
    headers = {"Content-Disposition": f'attachment; filename="{name}"'}
    return StreamingResponse(content, media_type=media_type, headers=headers)


def _documented(media_type: str) -> dict[int | str, dict[str, Any]]:
    return {200: {"content": {media_type: {"schema": {"type": "string"}}}}}


@router.get("/exports/tickets.csv", response_class=StreamingResponse, responses=_documented("text/csv"))
async def tickets_csv(principal: Staff, filters: Filters) -> StreamingResponse:
    return _download(_csv(await _tickets(principal, filters)), "text/csv", "tickets.csv")


@router.get("/exports/tickets.ndjson", response_class=StreamingResponse, responses=_documented("application/x-ndjson"))
async def tickets_ndjson(principal: Staff, filters: Filters) -> StreamingResponse:
    """One Ticket per line."""
    tickets = await _tickets(principal, filters)
    lines = (ticket.model_dump_json() + "\n" for ticket in tickets)
    return _download(lines, "application/x-ndjson", "tickets.ndjson")
