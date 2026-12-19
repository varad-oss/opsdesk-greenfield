"""Synthetic hotel provider. Writes participate in the ledger transaction."""

from datetime import date, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from opsdesk.core import tenancy
from opsdesk.core.errors import ProblemError, not_found
from opsdesk.core.events import publish
from opsdesk.core.ids import new_id
from opsdesk.core.money import Money
from opsdesk.core.time import now
from opsdesk.core.types import ActorRef
from opsdesk.travel import repository
from opsdesk.travel.events import RefundStatusChanged
from opsdesk.travel.models import BookingItemRow, BookingRow, RefundRow
from opsdesk.travel.policy import evaluate
from opsdesk.travel.schemas import BookingSnapshot, RefundEvent


async def _booking(session: AsyncSession, ref: str) -> BookingRow:
    row = await session.scalar(select(BookingRow).filter_by(booking_ref=ref).with_for_update())
    if not row:
        raise not_found("booking")
    return row


async def locked_snapshot(session: AsyncSession, ref: str) -> BookingSnapshot:
    """Bypass demo fallback for all quotes. Serialize submissions for the same booking."""
    row = await _booking(session, ref)
    if row.pending_operation_id:
        raise ProblemError("conflict", detail="A booking change is already in progress.")
    booking = (await repository.inventory(session, ref))[0]
    policy = None
    if len(booking.items) == 1 and booking.items[0].hotel:
        item = booking.items[0]
        terms = await repository.terms(session, item.id)
        if terms:
            policy = evaluate(terms, item, booked_at=booking.created_at)
    return BookingSnapshot(**booking.model_dump(), policy=policy)


async def reserve_change(session: AsyncSession, ref: str, operation_id: str) -> None:
    row = await _booking(session, ref)
    if row.status != "confirmed" or row.pending_operation_id:
        raise ProblemError("conflict")
    row.pending_operation_id = operation_id


async def confirm_change(
    session: AsyncSession, ref: str, item_id: str, operation_id: str, refund: Money, new_date: date | None
) -> tuple[str, str | None]:
    if tenancy.current().principal.role != "system":
        raise ProblemError("forbidden")
    row = await _booking(session, ref)
    if row.pending_operation_id != operation_id:
        raise ProblemError("upstream_rejected", detail="The reserved booking changed before confirmation.")
    # Release our own reservation on either confirmation or a terminal provider rejection.
    row.pending_operation_id = None
    if row.status != "confirmed":
        raise ProblemError("upstream_rejected")
    item = await session.scalar(select(BookingItemRow).filter_by(booking_ref=ref, id=item_id).with_for_update())
    if not item or item.status != "confirmed" or not item.check_in_at:
        raise ProblemError("upstream_rejected")
    refund_ref = None
    if new_date is None:
        row.status = item.status = "cancelled"
        receipt = "CNX-" + new_id("opn")[4:]
        if refund.amount_minor > 0:
            refund_id = new_id("rfd")
            refund_ref = "RF-" + refund_id[4:]
            at = now()
            history = RefundEvent(status="initiated", at=at, note="Cancellation confirmed by the hotel.")
            session.add(
                RefundRow(
                    id=refund_id,
                    agency_id=row.agency_id,
                    refund_ref=refund_ref,
                    booking_ref=ref,
                    operation_id=operation_id,
                    amount=refund.amount_minor,
                    destination="agency_wallet",
                    status="initiated",
                    expected_by=at + timedelta(days=7),
                    created_at=at,
                    history=[history.model_dump(mode="json")],
                )
            )
            event = RefundStatusChanged(refund_ref=refund_ref, booking_ref=ref, **{"from": None, "to": "initiated"})
            await publish(
                session,
                event.event_type,
                refund_ref,
                row.agency_id,
                ActorRef.from_principal(tenancy.current().principal),
                event,
            )
    else:
        hotel = item.details["hotel"]
        old = item.check_in_at.astimezone(ZoneInfo(hotel["timezone"]))
        item.check_in_at = old.replace(year=new_date.year, month=new_date.month, day=new_date.day)
        item.details = item.details | {
            "check_in": new_date.isoformat(),
            "check_out": (new_date + timedelta(days=hotel["nights"])).isoformat(),
        }
        receipt = "AMD-" + new_id("opn")[4:]
    row.last_operation_id = operation_id
    row.external_ref = receipt
    return receipt, refund_ref


async def check_receipt(
    session: AsyncSession,
    ref: str,
    operation_id: str,
    receipt: str | None,
    item_id: str,
    refund_ref: str | None,
    amount: Money,
    new_date: date | None,
) -> bool:
    """Read provider rows again without trusting the ledger's account of the outcome."""
    row = await _booking(session, ref)
    if not receipt or row.external_ref != receipt or row.last_operation_id != operation_id:
        return False
    current = (await repository.inventory(session, ref))[0]
    item = next((i for i in current.items if i.id == item_id), None)
    if not item:
        return False
    refunds = (await session.scalars(select(RefundRow).filter_by(operation_id=operation_id, booking_ref=ref))).all()
    if new_date is not None:
        return (
            row.status == item.status == "confirmed"
            and item.check_in == new_date
            and item.hotel is not None
            and item.check_out == new_date + timedelta(days=item.hotel.nights)
            and not refunds
            and not refund_ref
        )
    if row.status != "cancelled" or item.status != "cancelled":
        return False
    if amount.amount_minor == 0:
        return not refunds and not refund_ref
    return (
        len(refunds) == 1
        and refunds[0].refund_ref == refund_ref
        and refunds[0].amount == amount.amount_minor
        and refunds[0].destination == "agency_wallet"
        and refunds[0].status != "failed"
    )
