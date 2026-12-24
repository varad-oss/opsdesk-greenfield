"""Submit once, confirm from the durable worker, verify against fresh provider records."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.cases import public as cases
from opsdesk.core import tenancy
from opsdesk.core.errors import ProblemError
from opsdesk.core.ids import new_id
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef
from opsdesk.transactions import ledger, rules
from opsdesk.transactions.models import ApprovalRequestRow, ConsentRow, OperationAttemptRow, OperationRow, QuoteRow
from opsdesk.transactions.schemas import Consent, Operation
from opsdesk.transactions.testing import next_failure
from opsdesk.travel import public as travel


async def _authorize(session: AsyncSession, op: Operation) -> None:
    q = op.quote
    if op.state == "expired" or now() >= q.valid_until:
        raise ProblemError("quote_expired")
    if not op.consent_id:
        raise ProblemError("consent_required")
    record = await session.get(ConsentRow, op.consent_id)
    if not record or record.operation_id != op.id or record.decision != "approved":
        raise ProblemError("consent_required")
    rules.check_consent(Consent.model_validate(record.details["consent"]), q)
    if rules.needs_approval(q) or op.approval_id:
        approval = await session.get(ApprovalRequestRow, op.approval_id) if op.approval_id else None
        if (
            not approval
            or approval.operation_id != op.id
            or approval.state != "approved"
            or approval.details.get("quote_hash") != q.quote_hash
        ):
            raise ProblemError("approval_required")
    if op.state not in ("consented", "approved", "failed"):
        raise ProblemError("invalid_transition")
    original = await session.get(QuoteRow, q.id)
    if (
        not original
        or original.details.get("operation_id") != op.id
        or original.quote_hash != q.quote_hash
        or rules.quote_hash(q) != q.quote_hash
    ):
        raise ProblemError("consent_mismatch")
    try:
        fresh, agency, basis = await ledger.calculate(session, q, q.id)
    except ProblemError as error:
        if error.code in ("policy_violation", "not_found"):
            raise ProblemError("consent_mismatch", detail="The booking or supplier terms changed.") from error
        raise
    if now() >= q.valid_until:
        raise ProblemError("quote_expired")
    if (
        fresh.quote_hash != q.quote_hash
        or fresh.policy_tier_label != q.policy_tier_label
        or original.details["basis"] != basis
        or agency != op.agency_id
    ):
        raise ProblemError("consent_mismatch", detail="The booking or supplier terms changed. Request a new quote.")


async def _submit(session: AsyncSession, row: OperationRow, op: Operation, key: str) -> ProblemError | None:
    attempts = (await session.scalars(select(OperationAttemptRow).filter_by(operation_id=op.id))).all()
    if any(a.status == "superseded" and a.idempotency_key == key for a in attempts):
        raise ProblemError("conflict", detail="Use a fresh execution key for the new quote.")
    attempt = next((a for a in attempts if a.status != "superseded"), None)
    if attempt:
        if attempt.idempotency_key != key:
            raise ProblemError("conflict", detail="The operation already has an execution key.")
        if attempt.status == "submitted":
            return None
        if attempt.status != "upstream_unavailable" or op.state != "failed":
            return ProblemError("upstream_rejected")
    elif op.state in ("withdrawn", "verified", "submitted", "confirmed", "failed", "compensated", "compensating"):
        raise ProblemError("invalid_transition")
    try:
        await _authorize(session, op)
    except ProblemError as rejection:
        if rejection.code == "quote_expired" and op.state not in ("expired", "failed"):
            await ledger.move(session, row, op, "expired")
        return rejection
    if not attempt:
        attempt = OperationAttemptRow(
            id=new_id("opn"),
            agency_id=op.agency_id,
            operation_id=op.id,
            idempotency_key=key,
            status="executing",
            details={},
        )
        session.add(attempt)
    op.attempts += 1
    op.last_error = None
    await ledger.move(session, row, op, "executing")
    error = next_failure()
    attempt.details = {"attempts": op.attempts, "at": now().isoformat()}
    if error:
        op.last_error = error.to_problem()
        attempt.status = error.code
        await ledger.move(session, row, op, "failed", error.detail)
        return error
    await travel.reserve_change(session, op.booking_ref, op.id)
    attempt.status = "submitted"
    await ledger.move(session, row, op, "submitted")
    return None


async def execute(
    operation_id: str, actor: ActorRef, idempotency_key: str, *, expected_hash: str | None = None
) -> Operation:
    ledger.current_actor(actor)
    if not idempotency_key.strip() or len(idempotency_key) > 200:
        raise ProblemError("validation_failed", detail="An execution key is required.")
    async with cases.transaction() as session:
        row, op = await ledger.locked(session, operation_id)
        if expected_hash is not None and expected_hash != op.quote.quote_hash:
            raise ProblemError("consent_mismatch")
        error = await _submit(session, row, op, idempotency_key)
    # Persist failure and expiry history before mapping the result to a problem response.
    if error:
        raise error
    return op


def _new_date(op: Operation) -> date | None:
    return date.fromisoformat(op.quote.params["check_in"]) if op.type == "change_dates" else None


async def confirm(operation_id: str) -> None:
    if tenancy.current().principal.role != "system":
        raise ProblemError("forbidden")
    async with cases.transaction() as session:
        # A queued confirmation may outlive the demo scenario it belonged to.
        try:
            row, op = await ledger.locked(session, operation_id)
        except ProblemError as error:
            if error.code == "not_found":
                return
            raise
        if op.state != "submitted":
            return
        try:
            op.external_ref, op.refund_ref = await travel.confirm_change(
                session,
                op.booking_ref,
                op.quote.item_ids[0],
                op.id,
                op.quote.breakdown.refund,
                _new_date(op),
                operation_type=op.type,
                params=op.quote.params,
            )
        except ProblemError as error:
            if error.code != "upstream_rejected":
                raise
            op.last_error = error.to_problem()
            await ledger.move(session, row, op, "failed", error.detail)
            return
        await ledger.move(session, row, op, "confirmed")


async def verify(operation_id: str) -> Operation:
    ledger.current_actor()
    async with cases.transaction() as session:
        row, op = await ledger.locked(session, operation_id)
        if op.state == "verified":
            return op
        if op.state != "confirmed":
            raise ProblemError("invalid_transition")
        if await travel.check_receipt(
            session,
            op.booking_ref,
            op.id,
            op.external_ref,
            op.quote.item_ids[0],
            op.refund_ref,
            op.quote.breakdown.refund,
            _new_date(op),
            operation_type=op.type,
            params=op.quote.params,
        ):
            await ledger.move(session, row, op, "verified")
        else:
            error = ProblemError("upstream_rejected", detail="The booking or refund did not match the confirmation.")
            op.last_error = error.to_problem()
            await ledger.move(session, row, op, "failed", error.detail)
        return op
