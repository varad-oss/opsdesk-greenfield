"""HTTP routes, mounted under /api/v1 (contract §9.1, §9.2)."""

import csv
import io
import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from opsdesk.cases.public import TicketFilters, export_tickets
from opsdesk.core.deps import require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES
from opsdesk.core.tenancy import STAFF_ROLES, Principal
from opsdesk.core.time import iso_z

router = APIRouter(tags=["exports"], responses=PROBLEM_RESPONSES)
Staff = Annotated[Principal, Depends(require_roles(*STAFF_ROLES))]
Filters = Annotated[TicketFilters, Query()]
COLUMNS = (
    "ticket_number", "id", "agency_id", "requester_id", "title", "intent_code", "priority", "status", "booking_ref",
    "region", "assignee_id", "queue", "created_via", "sla_state", "sla_due_at", "created_at", "updated_at",
)  # fmt: skip
Chunks = AsyncIterator[list[dict[str, Any]]]


async def _nothing() -> Chunks:
    return
    yield


async def _chain(first: list[dict[str, Any]], rest: Chunks) -> Chunks:
    yield first
    async for chunk in rest:
        yield chunk


async def _tickets(principal: Principal, filters: TicketFilters) -> Chunks:
    """Reads the first rows before the answer starts, while a refused filter can still be an error."""
    if principal.role == "ops_agent":
        if filters.assignee_id not in (None, principal.user_id):
            return _nothing()
        filters = filters.model_copy(update={"assignee_id": principal.user_id})
    chunks = export_tickets(filters)
    return _chain(await anext(chunks, []), chunks)


def _plain(value: Any) -> Any:
    return iso_z(value) if isinstance(value, datetime) else value


def _cell(value: Any) -> Any:
    """Spreadsheets run text that starts like a formula, and agencies write the titles."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{value}"
    return _plain(value)


async def _csv(chunks: Chunks) -> AsyncIterator[str]:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(COLUMNS)
    async for chunk in chunks:
        writer.writerows([_cell(row[column]) for column in COLUMNS] for row in chunk)
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate()
    yield buffer.getvalue()


async def _ndjson(chunks: Chunks) -> AsyncIterator[str]:
    async for chunk in chunks:
        yield "".join(json.dumps(row, default=_plain, ensure_ascii=False) + "\n" for row in chunk)


def _download(content: AsyncIterator[str], media_type: str, name: str) -> StreamingResponse:
    headers = {"Content-Disposition": f'attachment; filename="{name}"'}
    return StreamingResponse(content, media_type=media_type, headers=headers)


def _documented(media_type: str) -> dict[int | str, dict[str, Any]]:
    return {200: {"content": {media_type: {"schema": {"type": "string"}}}}}


@router.get("/exports/tickets.csv", response_class=StreamingResponse, responses=_documented("text/csv"))
async def tickets_csv(principal: Staff, filters: Filters) -> StreamingResponse:
    """Every matching ticket, archived ones too, without a row limit. An agent gets only their own."""
    return _download(_csv(await _tickets(principal, filters)), "text/csv", "tickets.csv")


@router.get("/exports/tickets.ndjson", response_class=StreamingResponse, responses=_documented("application/x-ndjson"))
async def tickets_ndjson(principal: Staff, filters: Filters) -> StreamingResponse:
    """The CSV's rows with more columns, as one JSON object per line."""
    return _download(_ndjson(await _tickets(principal, filters)), "application/x-ndjson", "tickets.ndjson")
