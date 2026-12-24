"""Atomic ledger changes, guarded by an operation row lock and the caller's tenant."""

from typing import Any, Literal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.cases import public as cases
from opsdesk.core import tenancy
from opsdesk.core.errors import ProblemError, not_found
from opsdesk.core.events import EventPayload, publish
from opsdesk.core.ids import new_id
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef
from opsdesk.knowledge.public import same_rate_enabled
from opsdesk.platform import public as platform
from opsdesk.transactions import events, rules
from opsdesk.transactions.models import ApprovalRequestRow, ConsentRow, OperationAttemptRow, OperationRow, QuoteRow
from opsdesk.transactions.schemas import (
    ApprovalRequest,
    ApprovalView,
    Channel,
    Consent,
    Decision,
    HistoryEntry,
    LedgerCondition,
    Operation,
    OperationState,
    OperationType,
    Quote,
    QuoteInput,
)
from opsdesk.travel import public as travel


def current_actor(actor: ActorRef | None = None) -> ActorRef:
    principal = tenancy.current().principal
    expected = ActorRef.from_principal(principal)
    if principal.role == "supplier" or (actor is not None and actor != expected):
        raise ProblemError("forbidden")
    return expected


async def locked(session: AsyncSession, operation_id: str) -> tuple[OperationRow, Operation]:
    row = await session.scalar(select(OperationRow).filter_by(id=operation_id).with_for_update())
    if not row:
        raise not_found("operation")
    return row, Operation.model_validate(row.details)


async def get(operation_id: str) -> Operation:
    current_actor()
    async with cases.transaction() as session:
        row = await session.get(OperationRow, operation_id)
        if not row:
            raise not_found("operation")
        return Operation.model_validate(row.details)


async def emit(session: AsyncSession, op: Operation, event: EventPayload, subject: str) -> None:
    await publish(session, event.event_type, subject, op.agency_id, current_actor(), event)


async def move(
    session: AsyncSession, row: OperationRow, op: Operation, state: OperationState, note: str | None = None
) -> None:
    before = op.state if op.history else None
    if before:
        rules.check_transition(before, state)
    elif state != "proposed":
        raise ProblemError("invalid_transition")
    actor = current_actor()
    op.history.append(HistoryEntry(state=state, at=now(), actor=actor, note=note))
    row.state = op.state = state
    row.quote_id = op.quote.id
    row.details = op.model_dump(mode="json")
    event = events.OperationStateChanged.model_validate(
        {
            "operation_id": op.id,
            "booking_ref": op.booking_ref,
            "from": before,
            "to": state,
            "ticket_id": op.ticket_id,
            "session_id": op.session_id,
        }
    )
    data = event.model_dump(by_alias=True) | {
        "quote_id": op.quote.id,
        "consent_id": op.consent_id,
        "approval_id": op.approval_id,
        "attempts": op.attempts,
        "external_ref": op.external_ref,
    }
    await emit(session, op, event, op.id)
    await platform.audit(event.event_type, "operation", op.id, data, actor, session=session)
    if op.ticket_id:
        await cases.append_timeline(
            op.ticket_id,
            "operation.state_changed",
            f"{op.type.replace('_', ' ').capitalize()} · {op.booking_ref} · {state.replace('_', ' ')}",
            data,
            actor,
        )


async def calculate(session: AsyncSession, request: QuoteInput, quote_id: str) -> tuple[Quote, str, dict[str, Any]]:
    booking = await travel.locked_snapshot(session, request.booking_ref)
    waiver_ref = conditions = None
    if "waiver_id" in request.params:
        # Keep the supplier evidence and PDF stack off the ordinary booking and demo reset paths.
        from opsdesk.supply import public as supply

        waiver_id = request.params["waiver_id"]
        if not isinstance(waiver_id, str) or len(booking.items) != 1:
            raise ProblemError("validation_failed")
        item = booking.items[0]
        waiver_ref, conditions = await supply.approved_waiver(
            session, waiver_id, booking.agency_id, booking.booking_ref, item.supplier_id, [item.id]
        )
    if request.operation_type == "change_dates" and not await same_rate_enabled(session):
        raise ProblemError("policy_violation", detail="The same-rate policy is unavailable.")
    result = rules.price(request, booking, quote_id, waiver_ref, conditions)
    # Even a same-rate amendment or traveller spelling fix can change which stay or guest an operation affects.
    basis = booking.model_dump(mode="json", include={"id", "created_at", "items", "paid", "travellers"})
    return result, booking.agency_id, basis


async def _new_quote(session: AsyncSession, request: QuoteInput) -> Quote:
    q, agency_id, basis = await calculate(session, request, new_id("qte"))
    session.add(
        QuoteRow(
            id=q.id,
            agency_id=agency_id,
            booking_ref=q.booking_ref,
            quote_hash=q.quote_hash,
            valid_until=q.valid_until,
            details={"quote": q.model_dump(mode="json"), "basis": basis},
        )
    )
    return q


async def quote(
    operation_type: OperationType, booking_ref: str, item_ids: list[str], params: dict[str, Any], actor: ActorRef
) -> Quote:
    current_actor(actor)
    async with cases.transaction() as session:
        return await _new_quote(
            session,
            QuoteInput(operation_type=operation_type, booking_ref=booking_ref, item_ids=item_ids, params=params),
        )


async def open_for_booking(session: AsyncSession, booking_ref: str) -> list[Operation]:
    """Only live requests compete for consent. A submitted change outlives its quote."""
    stmt = (
        select(OperationRow.details)
        .join(QuoteRow, QuoteRow.id == OperationRow.quote_id)
        .where(
            OperationRow.booking_ref == booking_ref,
            OperationRow.state.not_in(("expired", "withdrawn", "verified", "compensated")),
            or_(
                QuoteRow.valid_until > now(),
                OperationRow.state.in_(("executing", "submitted", "confirmed", "compensating")),
                OperationRow.details["external_ref"].astext.is_not(None),
            ),
        )
        .order_by(OperationRow.id)
    )
    return [Operation.model_validate(data) for data in await session.scalars(stmt)]


async def _check_available(session: AsyncSession, booking_ref: str, own_id: str | None = None) -> None:
    # The caller holds the booking row lock until commit, including across different quote IDs.
    if any(op.id != own_id for op in await open_for_booking(session, booking_ref)):
        raise ProblemError("conflict", detail="This booking already has an open operation.")


async def open_operation(quote_id: str, ticket_id: str | None, session_id: str | None, actor: ActorRef) -> Operation:
    current_actor(actor)
    async with cases.transaction() as session:
        record = await session.scalar(select(QuoteRow).filter_by(id=quote_id).with_for_update())
        if not record:
            raise not_found("quote")
        q = Quote.model_validate(record.details["quote"])
        if now() >= q.valid_until:
            raise ProblemError("quote_expired")
        if record.details.get("operation_id"):
            raise ProblemError("conflict", detail="This quote is already bound to an operation.")
        if ticket_id:
            ticket = await cases.get_ticket(ticket_id)
            if ticket.agency_id != record.agency_id or ticket.booking_ref not in (None, q.booking_ref):
                raise ProblemError("validation_failed", detail="The ticket must match the booking.")
        await travel.locked_snapshot(session, q.booking_ref)
        await _check_available(session, q.booking_ref)
        op = Operation(
            id=new_id("opn"),
            ticket_id=ticket_id,
            session_id=session_id,
            agency_id=record.agency_id,
            type=q.operation_type,
            booking_ref=q.booking_ref,
            state="proposed",
            quote=q,
            created_by=actor,
        )
        record.details = record.details | {"operation_id": op.id}
        row = OperationRow(
            id=op.id, agency_id=op.agency_id, booking_ref=q.booking_ref, ticket_id=ticket_id, session_id=session_id
        )
        session.add(row)
        for state in ("proposed", "quoted", "awaiting_consent"):
            await move(session, row, op, state)
        return op


async def _request_approval(session: AsyncSession, row: OperationRow, op: Operation) -> None:
    request = ApprovalRequest(
        id=new_id("apr"), operation_id=op.id, reason="Charge or refund meets the approval threshold."
    )
    op.approval_id = request.id
    session.add(
        ApprovalRequestRow(
            id=request.id,
            agency_id=op.agency_id,
            operation_id=op.id,
            state="pending",
            details=request.model_dump(mode="json") | {"quote_hash": op.quote.quote_hash},
        )
    )
    await move(session, row, op, "awaiting_approval")
    await emit(
        session, op, events.ApprovalRequested(approval_id=request.id, operation_id=op.id, state="pending"), request.id
    )


async def record_consent(
    operation_id: str,
    quote_hash: str,
    decision: Decision,
    conditions: list[LedgerCondition],
    actor: ActorRef,
    channel: Channel,
    evidence_message_id: str | None = None,
    *,
    request_id: str | None = None,
) -> Consent:
    current_actor(actor)
    if tenancy.current().principal.role in ("system", "admin"):
        raise ProblemError("forbidden")
    async with cases.transaction() as session:
        row, op = await locked(session, operation_id)
        q = op.quote
        if q.quote_hash != quote_hash or rules.quote_hash(q) != quote_hash:
            raise ProblemError("consent_mismatch")
        if op.state != "awaiting_consent":
            raise ProblemError("quote_expired" if op.state == "expired" else "invalid_transition")
        if now() < q.valid_until:
            consent = Consent(
                id=new_id("cns"),
                operation_id=op.id,
                actor=actor,
                recorded_at=now(),
                expires_at=q.valid_until,
                quote_hash=quote_hash,
                decision=decision,
                conditions=conditions,
                channel=channel,
                evidence_message_id=evidence_message_id,
            )
            session.add(
                ConsentRow(
                    id=consent.id,
                    agency_id=op.agency_id,
                    operation_id=op.id,
                    quote_hash=quote_hash,
                    decision=decision,
                    details={"consent": consent.model_dump(mode="json"), "request_id": request_id},
                )
            )
            op.consent_id = consent.id
            await emit(
                session,
                op,
                events.ConsentRecorded(operation_id=op.id, consent_id=consent.id, decision=decision),
                consent.id,
            )
            await move(session, row, op, "consented" if decision == "approved" else "withdrawn")
            if decision == "approved" and rules.needs_approval(q):
                await _request_approval(session, row, op)
            return consent
        await move(session, row, op, "expired")
    raise ProblemError("quote_expired")


async def refresh(operation_id: str, *, withdraw: bool = False, expected_hash: str | None = None) -> Operation:
    current_actor()
    async with cases.transaction() as session:
        row, op = await locked(session, operation_id)
        if expected_hash is not None and expected_hash != op.quote.quote_hash:
            raise ProblemError("consent_mismatch", detail="This quote changed. Review the new terms.")
        if op.state == "failed":
            # Only a failure before the provider accepted the action can be abandoned safely.
            attempt = await session.scalar(
                select(OperationAttemptRow).where(
                    OperationAttemptRow.operation_id == op.id, OperationAttemptRow.status != "superseded"
                )
            )
            if not attempt or attempt.status not in ("upstream_unavailable", "upstream_rejected") or op.external_ref:
                raise ProblemError("invalid_transition", detail="A submitted change needs reconciliation.")
            attempt.details = attempt.details | {"quote_id": op.quote.id, "failure": attempt.status}
            attempt.status = "superseded"
        if withdraw:
            await move(session, row, op, "withdrawn")
            return op
        if op.state != "expired":
            await move(session, row, op, "expired", "Superseded by a new quote.")
        op.quote = await _new_quote(session, op.quote)
        await _check_available(session, op.booking_ref, op.id)
        op.last_error = None
        await session.flush()
        record = await session.get(QuoteRow, op.quote.id)
        assert record is not None
        record.details = record.details | {"operation_id": op.id}
        op.consent_id = op.approval_id = None
        await move(session, row, op, "quoted")
        await move(session, row, op, "awaiting_consent")
        return op


def approver() -> ActorRef:
    principal = tenancy.current().principal
    if principal.role not in ("ops_lead", "escalation_manager") or principal.acting_as != "human":
        raise ProblemError("forbidden")
    return current_actor()


async def pending_approvals() -> list[ApprovalView]:
    approver()
    async with cases.transaction() as session:
        stmt = (
            select(ApprovalRequestRow, OperationRow)
            .join(OperationRow, OperationRow.id == ApprovalRequestRow.operation_id)
            .where(
                ApprovalRequestRow.state == "pending",
                OperationRow.state == "awaiting_approval",
                OperationRow.details["approval_id"].astext == ApprovalRequestRow.id,
            )
            .order_by(ApprovalRequestRow.id)
        )
        return [
            ApprovalView.model_validate(a.details | {"operation": o.details})
            for a, o in await session.execute(stmt)
            if Operation.model_validate(o.details).quote.valid_until > now()
        ]


async def decide(approval_id: str, decision: Literal["approved", "rejected"], note: str) -> ApprovalRequest:
    actor = approver()
    async with cases.transaction() as session:
        operation_id = await session.scalar(select(ApprovalRequestRow.operation_id).filter_by(id=approval_id))
        if not operation_id:
            raise not_found("approval")
        row, op = await locked(session, operation_id)
        record = await session.get(ApprovalRequestRow, approval_id, with_for_update=True)
        if (
            not record
            or record.state != "pending"
            or op.state != "awaiting_approval"
            or op.approval_id != approval_id
            or record.details["quote_hash"] != op.quote.quote_hash
        ):
            raise ProblemError("invalid_transition")
        if decision == "approved":
            consent = await session.get(ConsentRow, op.consent_id) if op.consent_id else None
            if not consent or consent.operation_id != op.id or consent.quote_hash != op.quote.quote_hash:
                raise ProblemError("consent_mismatch")
            recorded_by = Consent.model_validate(consent.details["consent"]).actor
            if not actor.id or any(
                actor.id in (person.id, person.on_behalf_of) for person in (op.created_by, recorded_by)
            ):
                raise ProblemError(
                    "forbidden", detail="Approval requires a different person from the requester and consent recorder."
                )
        if now() < op.quote.valid_until:
            record.state = decision
            request = ApprovalRequest.model_validate(
                record.details | {"state": decision, "decided_by": actor, "decided_at": now()}
            )
            record.details = record.details | request.model_dump(mode="json") | {"note": note}
            await move(session, row, op, "approved" if decision == "approved" else "withdrawn")
            await emit(
                session,
                op,
                events.ApprovalDecided(approval_id=approval_id, operation_id=op.id, state=decision),
                approval_id,
            )
            return request
        await move(session, row, op, "expired")
    raise ProblemError("quote_expired")


async def list_operations(
    booking_ref: str | None = None, ticket_id: str | None = None, state: OperationState | None = None
) -> list[Operation]:
    current_actor()
    stmt = select(OperationRow).order_by(OperationRow.id.desc())
    if booking_ref is not None:
        stmt = stmt.filter_by(booking_ref=booking_ref)
    if ticket_id is not None:
        stmt = stmt.filter_by(ticket_id=ticket_id)
    if state is not None:
        stmt = stmt.filter_by(state=state)
    async with cases.transaction() as session:
        return [Operation.model_validate(row.details) for row in await session.scalars(stmt)]
