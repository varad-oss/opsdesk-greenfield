"""Staff tools for the supplier desk. Communication retries share a durable receipt."""

import hashlib
import json
from collections.abc import Awaitable, Callable

from pydantic import BaseModel
from sqlalchemy import func, select

from opsdesk.cases import public as cases
from opsdesk.core.errors import ProblemError, not_found
from opsdesk.core.tenancy import STAFF_ROLES, Role
from opsdesk.core.tools import ToolContext, ToolOutput, ToolSpec, guarded
from opsdesk.core.types import SourceRef
from opsdesk.supply import threads, waivers
from opsdesk.supply.models import CommandReceipt, SideConversationRow
from opsdesk.supply.schemas import (
    OpenConversation,
    ReconfirmResult,
    SideConversation,
    SideMessage,
    SideMessageInput,
    SupplyBody,
    WaiverInput,
    WaiverRequest,
)

ROLES: frozenset[Role] = STAFF_ROLES | {"system"}


class ThreadQuery(SupplyBody):
    ticket_id: str | None = None
    booking_ref: str | None = None


class Conversations(BaseModel):
    conversations: list[SideConversation]


class SendInput(SideMessageInput):
    side_conversation_id: str


class ByWaiver(SupplyBody):
    waiver_id: str


class ByBooking(SupplyBody):
    booking_ref: str


async def once[T: BaseModel](
    ctx: ToolContext, body: BaseModel, ticket_id: str, result: type[T], send: Callable[[], Awaitable[T]]
) -> T:
    threads.require_service()
    if not ctx.idempotency_key or ctx.ticket_id not in (None, ticket_id):
        raise ProblemError("validation_failed")
    async with cases.transaction() as s:
        ticket = await cases.get_ticket(ticket_id)
        key = json.dumps([ticket.agency_id, ctx.principal.user_id, result.__name__, ctx.idempotency_key])
        digest = hashlib.sha256(json.dumps(body.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()
        await s.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))
        receipt = await s.get(CommandReceipt, key)
        if receipt:
            if receipt.fingerprint != digest:
                raise ProblemError("idempotency_key_reused")
            return result.model_validate(receipt.result)
        value = await send()
        s.add(
            CommandReceipt(
                agency_id=ticket.agency_id, command_key=key, fingerprint=digest, result=value.model_dump(mode="json")
            )
        )
        return value


def output[T: BaseModel](ctx: ToolContext, data: T, ref: str, summary: str) -> ToolOutput[T]:
    return ToolOutput(data, summary, [SourceRef(kind="supplier_system", ref=ref, label="Supplier desk", as_of=ctx.now)])


async def open_conversation(ctx: ToolContext, body: OpenConversation) -> ToolOutput[SideConversation]:
    value = await once(ctx, body, body.ticket_id, SideConversation, lambda: threads.open_side_conversation(body))
    return output(ctx, value, value.id, "Supplier conversation opened")


async def send(ctx: ToolContext, body: SendInput) -> ToolOutput[SideMessage]:
    async with cases.transaction() as s:
        row = await s.get(SideConversationRow, body.side_conversation_id)
        if not row:
            raise not_found("side conversation")
        message = SideMessageInput(body=body.body, structured=body.structured)
        value = await once(ctx, body, row.ticket_id, SideMessage, lambda: threads.send_message(row.id, message))
        return output(ctx, value, value.id, "Message added to supplier conversation")


async def query(ctx: ToolContext, body: ThreadQuery) -> ToolOutput[Conversations]:
    values = await threads.list_side_conversations(body.ticket_id, body.booking_ref)
    return output(
        ctx,
        Conversations(conversations=values),
        body.ticket_id or body.booking_ref or "inbox",
        f"{len(values)} conversations",
    )


async def request(ctx: ToolContext, body: WaiverInput) -> ToolOutput[WaiverRequest]:
    value = await once(ctx, body, body.ticket_id, WaiverRequest, lambda: waivers.request_waiver(body))
    return output(ctx, value, value.id, "Waiver requested")


async def read(ctx: ToolContext, body: ByWaiver) -> ToolOutput[WaiverRequest]:
    value = await waivers.get_waiver(body.waiver_id)
    return output(ctx, value, value.id, f"Waiver {value.state}")


async def reconfirm(ctx: ToolContext, body: ByBooking) -> ToolOutput[ReconfirmResult]:
    value = await waivers.reconfirm(body.booking_ref)
    return ToolOutput(value, f"Hotel status {value.status}", [value.source])


def spec[I: BaseModel, T: BaseModel](
    name: str,
    description: str,
    request_model: type[I],
    response: type[T],
    handler: Callable[[ToolContext, I], Awaitable[ToolOutput[T]]],
    *,
    write: bool = False,
) -> ToolSpec:
    return ToolSpec(
        name="supply." + name,
        description=description,
        input_model=request_model,
        output_model=response,
        side_effect="communicate" if write else "read",
        allowed_roles=ROLES,
        idempotent=True,
        model_visible=not write,
        owner="M3",
        source_kind="supplier_system",
        handler=guarded(ROLES, handler),
    )


TOOLS = [
    spec(
        "open_side_conversation",
        "Open a ticket thread with explicit recipients.",
        OpenConversation,
        SideConversation,
        open_conversation,
        write=True,
    ),
    spec(
        "send_side_message", "Send a message to existing thread recipients.", SendInput, SideMessage, send, write=True
    ),
]
# The current agent requires private stand-in classes for these four results.
SUPPLIER_TOOLS = [
    spec("list_side_conversations", "List linked supplier conversations.", ThreadQuery, Conversations, query),
    spec("request_waiver", "Request a hotel cancellation waiver.", WaiverInput, WaiverRequest, request, write=True),
    spec("get_waiver", "Check the supplier decision.", ByWaiver, WaiverRequest, read),
    spec("reconfirm_booking", "Check a hotel reservation.", ByBooking, ReconfirmResult, reconfirm),
]
