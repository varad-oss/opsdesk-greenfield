"""Supplier facts for the ledger. Supplier decisions are never accepted from quote parameters."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.core import db, tenancy
from opsdesk.core.errors import ProblemError, not_found
from opsdesk.supply.models import WaiverRequestRow
from opsdesk.supply.schemas import (
    OpenConversation,
    ReconfirmResult,
    SideConversation,
    SideMessage,
    SideMessageInput,
    SideParticipant,
    SupplierAnswer,
    SupplierAsk,
    WaiverInput,
    WaiverRequest,
)
from opsdesk.supply.threads import list_side_conversations, open_side_conversation, send_message
from opsdesk.supply.waivers import get_waiver, reconfirm, request_waiver

__all__ = [
    "OpenConversation",
    "ReconfirmResult",
    "SideConversation",
    "SideMessage",
    "SideMessageInput",
    "SideParticipant",
    "SupplierAnswer",
    "SupplierAsk",
    "WaiverInput",
    "WaiverRequest",
    "approved_waiver",
    "get_waiver",
    "list_side_conversations",
    "open_side_conversation",
    "reconfirm",
    "request_waiver",
    "send_message",
]


async def approved_waiver(
    session: AsyncSession, waiver_id: str, agency_id: str, booking_ref: str, supplier_id: str, item_ids: list[str]
) -> tuple[str, str | None]:
    # A supplier conversation is private. Read only the scoped decision for the
    # agency of the locked booking, then restore the caller before any more writes.
    ctx = tenancy.current()
    if not ctx.is_staff and (ctx.principal.role not in ("agency_user", "system") or agency_id != ctx.agency_id):
        raise not_found("waiver")
    stmt = (
        select(WaiverRequestRow.state, WaiverRequestRow.details)
        .filter_by(id=waiver_id, agency_id=agency_id, booking_ref=booking_ref, supplier_id=supplier_id)
        .with_for_update()
    )
    await session.flush()
    try:
        with tenancy.use(tenancy.system_principal(agency_id)):
            await db.apply_tenant_settings(session)
            row = (await session.execute(stmt)).one_or_none()
    finally:
        await db.apply_tenant_settings(session)
    if row is None:
        raise not_found("waiver")
    ref = row.details.get("waiver_ref")
    if (
        row.state != "approved"
        or not isinstance(ref, str)
        or not ref
        or sorted(row.details.get("item_ids", [])) != sorted(item_ids)
    ):
        raise ProblemError("policy_violation", detail="A valid approval for the selected item is required.")
    return ref, row.details.get("conditions")
