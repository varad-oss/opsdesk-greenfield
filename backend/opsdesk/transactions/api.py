"""Server-priced quotes and tenant-scoped operation and approval endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query

from opsdesk.core.deps import require_roles
from opsdesk.core.errors import PROBLEM_RESPONSES
from opsdesk.core.pagination import Page, PageParams, paginate
from opsdesk.core.tenancy import STAFF_ROLES
from opsdesk.transactions import ledger, public
from opsdesk.transactions.schemas import (
    ApprovalNote,
    ApprovalRequest,
    ApprovalView,
    Consent,
    ConsentInput,
    OpenInput,
    Operation,
    OperationState,
    Quote,
    QuoteInput,
)

router = APIRouter(
    prefix="/transactions",
    tags=["transactions"],
    responses=PROBLEM_RESPONSES,
    dependencies=[Depends(require_roles(*STAFF_ROLES, "agency_user"))],
)
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=200, pattern=r"\S")]


class OperationQuery(PageParams):
    booking_ref: str | None = None
    ticket_id: str | None = None
    state: OperationState | None = None


@router.post("/quotes")
async def quote(body: QuoteInput) -> Quote:
    return await public.quote(body.operation_type, body.booking_ref, body.item_ids, body.params, ledger.current_actor())


@router.post("/operations")
async def open_operation(body: OpenInput, key: Key) -> Operation:
    return await public.open_operation(body.quote_id, body.ticket_id, body.session_id, ledger.current_actor())


@router.get("/operations")
async def operations(query: Annotated[OperationQuery, Query()]) -> Page[Operation]:
    return paginate(await public.list_operations(query.booking_ref, query.ticket_id, query.state), query)


@router.get("/operations/{operation_id}")
async def get_operation(operation_id: str) -> Operation:
    return await public.get(operation_id)


@router.post("/operations/{operation_id}/consent")
async def consent(operation_id: str, body: ConsentInput, key: Key) -> Consent:
    return await public.record_consent(
        operation_id,
        body.quote_hash,
        body.decision,
        body.conditions,
        ledger.current_actor(),
        body.channel,
        body.evidence_message_id,
    )


@router.post("/operations/{operation_id}/requote")
async def requote(operation_id: str, expected_hash: str | None = None) -> Operation:
    return await ledger.refresh(operation_id, expected_hash=expected_hash)


@router.post("/operations/{operation_id}/execute")
async def execute(operation_id: str, key: Key, expected_hash: str | None = None) -> Operation:
    return await public.execute(operation_id, ledger.current_actor(), key, expected_hash=expected_hash)


@router.post("/operations/{operation_id}/verify")
async def verify(operation_id: str) -> Operation:
    return await public.verify(operation_id)


@router.post("/operations/{operation_id}/withdraw")
async def withdraw(operation_id: str, expected_hash: str | None = None) -> Operation:
    return await ledger.refresh(operation_id, withdraw=True, expected_hash=expected_hash)


@router.get("/approvals")
async def approvals(page: Annotated[PageParams, Query()]) -> Page[ApprovalView]:
    return paginate(await ledger.pending_approvals(), page)


@router.post("/approvals/{approval_id}/approve")
async def approve(approval_id: str, body: ApprovalNote) -> ApprovalRequest:
    return await ledger.decide(approval_id, "approved", body.note)


@router.post("/approvals/{approval_id}/reject")
async def reject(approval_id: str, body: ApprovalNote) -> ApprovalRequest:
    return await ledger.decide(approval_id, "rejected", body.note)
