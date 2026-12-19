"""Ledger handlers for the deterministic coordinator (contract §11.2).

M1 must provide the authenticated ConsentRequest lookup before these replace its stand-ins.
"""

from collections.abc import Awaitable, Callable

from pydantic import BaseModel, Field
from sqlalchemy import func, select

from opsdesk.agent import public as agent_public
from opsdesk.cases import public as cases
from opsdesk.core.errors import ProblemError
from opsdesk.core.tenancy import STAFF_ROLES, Role
from opsdesk.core.tools import ToolContext, ToolOutput, ToolSpec, guarded
from opsdesk.core.types import SourceRef
from opsdesk.transactions import ledger, public
from opsdesk.transactions.models import ConsentRow, QuoteRow
from opsdesk.transactions.schemas import Body, ConsentInput, Decision, Operation, Quote, QuoteInput

SCOPED: frozenset[Role] = STAFF_ROLES | {"agency_user", "system"}
CONSENT: frozenset[Role] = SCOPED - {"admin", "system"}


class QuoteOperationInput(QuoteInput):
    session_id: str | None = None
    ticket_id: str | None = None


class QuoteOperationOutput(BaseModel):
    quote: Quote
    operation: Operation


class ById(Body):
    operation_id: str


class ExecuteInput(ById):
    quote_hash: str


class RecordInput(ExecuteInput):
    consent_request_id: str = Field(min_length=1)
    decision: Decision


# The resolver authenticates the pending decision, including the conditions the user actually selected.
ConsentResolver = Callable[[ToolContext, RecordInput], Awaitable[ConsentInput]]


def source(ctx: ToolContext, op: Operation) -> SourceRef:
    return SourceRef(kind="opsdesk_ledger", ref=op.id, label="Booking operation", as_of=ctx.now)


def result(ctx: ToolContext, op: Operation) -> ToolOutput[Operation]:
    return ToolOutput(op, f"{op.booking_ref} · {op.state.replace('_', ' ')}", [source(ctx, op)])


async def propose(ctx: ToolContext, data: QuoteOperationInput) -> ToolOutput[QuoteOperationOutput]:
    if (
        data.session_id not in (None, ctx.session_id)
        or data.ticket_id not in (None, ctx.ticket_id)
        or not ctx.idempotency_key
        or not ctx.principal.user_id
    ):
        raise ProblemError("forbidden")
    actor = ledger.current_actor()
    key = f"proposal:{ctx.principal.user_id}:{ctx.idempotency_key}"
    request = data.model_dump(mode="json") | {"session_id": ctx.session_id, "ticket_id": ctx.ticket_id}
    async with cases.transaction() as session:
        # A node may restart between the commit and receipt of the response.
        await session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(key, 0))))
        row = await session.scalar(select(QuoteRow).where(QuoteRow.details["proposal_key"].astext == key))
        if row:
            if row.details["request"] != request:
                raise ProblemError("idempotency_key_reused")
            op = await public.get(row.details["operation_id"])
            if op.quote.id != row.id:
                raise ProblemError("quote_expired")
        else:
            quote = await public.quote(data.operation_type, data.booking_ref, data.item_ids, data.params, actor)
            op = await public.open_operation(quote.id, ctx.ticket_id, ctx.session_id, actor)
            row = await session.get(QuoteRow, quote.id)
            assert row
            row.details = row.details | {"proposal_key": key, "request": request}
    return ToolOutput(QuoteOperationOutput(quote=op.quote, operation=op), "Quote ready for consent", [source(ctx, op)])


async def read(ctx: ToolContext, data: ById) -> ToolOutput[Operation]:
    return result(ctx, await public.get(data.operation_id))


def check_binding(ctx: ToolContext, data: ExecuteInput, op: Operation) -> None:
    if (op.session_id, op.ticket_id) != (ctx.session_id, ctx.ticket_id) or op.created_by != ledger.current_actor():
        raise ProblemError("forbidden")
    if op.quote.quote_hash != data.quote_hash:
        raise ProblemError("consent_mismatch")


async def submit(ctx: ToolContext, data: ExecuteInput) -> ToolOutput[Operation]:
    check_binding(ctx, data, await public.get(data.operation_id))
    return result(
        ctx,
        await public.execute(
            data.operation_id, ledger.current_actor(), ctx.idempotency_key, expected_hash=data.quote_hash
        ),
    )


async def verify(ctx: ToolContext, data: ById) -> ToolOutput[Operation]:
    return result(ctx, await public.verify(data.operation_id))


def ledger_tools(resolve: ConsentResolver) -> list[ToolSpec]:
    async def record(ctx: ToolContext, data: RecordInput) -> ToolOutput[Operation]:
        if not ctx.session_id:
            raise ProblemError("consent_required")
        async with cases.transaction() as session:
            _, op = await ledger.locked(session, data.operation_id)
            check_binding(ctx, data, op)
            actor = ledger.current_actor()
            if op.consent_id:
                prior = await session.get(ConsentRow, op.consent_id)
                if (
                    prior
                    and prior.details.get("request_id") == data.consent_request_id
                    and prior.decision == data.decision
                    and prior.details["consent"]["actor"] == actor.model_dump(mode="json")
                ):
                    return result(ctx, op)
                raise ProblemError("consent_mismatch")
            proof = await resolve(ctx, data)
            if proof.quote_hash != data.quote_hash or proof.decision != data.decision:
                raise ProblemError("consent_mismatch")
            await public.record_consent(
                op.id,
                proof.quote_hash,
                proof.decision,
                proof.conditions,
                actor,
                proof.channel,
                proof.evidence_message_id,
                request_id=data.consent_request_id,
            )
            return result(ctx, await public.get(op.id))

    return [
        ToolSpec(
            name="transactions.quote_operation",
            description="Price and open a booking operation.",
            input_model=QuoteOperationInput,
            output_model=QuoteOperationOutput,
            side_effect="propose",
            allowed_roles=CONSENT,
            idempotent=True,
            owner="M3",
            source_kind="opsdesk_ledger",
            handler=guarded(CONSENT, propose),
        ),
        ToolSpec(
            name="transactions.get_operation",
            description="Read a booking operation.",
            input_model=ById,
            output_model=Operation,
            side_effect="read",
            allowed_roles=SCOPED,
            idempotent=True,
            owner="M3",
            source_kind="opsdesk_ledger",
            handler=guarded(SCOPED, read),
        ),
        ToolSpec(
            name="transactions.record_consent",
            description="Record the authenticated consent decision.",
            input_model=RecordInput,
            output_model=Operation,
            side_effect="write",
            allowed_roles=CONSENT,
            idempotent=True,
            owner="M3",
            source_kind="opsdesk_ledger",
            model_visible=False,
            handler=guarded(CONSENT, record),
        ),
        ToolSpec(
            name="transactions.execute_operation",
            description="Submit a consented booking operation.",
            input_model=ExecuteInput,
            output_model=Operation,
            side_effect="transact",
            allowed_roles=CONSENT,
            idempotent=True,
            owner="M3",
            source_kind="opsdesk_ledger",
            model_visible=False,
            requires_consent=True,
            approval_policy="threshold",
            handler=guarded(CONSENT, submit),
        ),
        ToolSpec(
            name="transactions.verify_operation",
            description="Verify the provider's confirmation and refund.",
            input_model=ById,
            output_model=Operation,
            side_effect="read",
            allowed_roles=SCOPED,
            idempotent=True,
            owner="M3",
            source_kind="opsdesk_ledger",
            handler=guarded(SCOPED, verify),
        ),
    ]


async def _resolve_consent(ctx: ToolContext, data: RecordInput) -> ConsentInput:
    proof = await agent_public.resolve_consent(
        ctx,
        operation_id=data.operation_id,
        consent_request_id=data.consent_request_id,
        quote_hash=data.quote_hash,
        decision=data.decision,
    )
    return ConsentInput.model_validate(proof)


TOOLS: list[ToolSpec] = ledger_tools(_resolve_consent)
