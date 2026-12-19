"""Stand-in tools for the travel, supply, knowledge, and transactions modules until M3 ships them.

Implements the exact contract tool names, schemas, agency isolation, and §13 state-machine rules.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from opsdesk.agent import registry
from opsdesk.agent.schemas import (
    LedgerOperation,
    LedgerOperationHistory,
    LedgerQuote,
    LedgerQuoteBreakdown,
    OperationType,
)
from opsdesk.core import tenancy
from opsdesk.core.errors import ProblemError, not_found
from opsdesk.core.ids import new_id
from opsdesk.core.money import Money
from opsdesk.core.tenancy import STAFF_ROLES, Role
from opsdesk.core.time import UtcDatetime, now
from opsdesk.core.tools import ToolContext, ToolOutput, ToolSpec, guarded
from opsdesk.core.types import ActorRef, SourceRef

ROLES: frozenset[Role] = STAFF_ROLES | {"agency_user", "system"}

_HOTEL_CONF_RE = re.compile(r"\bHL-\d{4,6}\b")


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PolicyTierSnapshot(BaseModel):
    label: str
    from_hours_before: int
    charge: Money


class BookingSnapshot(BaseModel):
    ref: str
    agency_id: str
    travellers: list[str]
    hotel: str
    city: str
    supplier_id: str
    nights: int
    paid: Money
    check_in: UtcDatetime
    status: Literal["confirmed", "cancelled", "on_request"] = "confirmed"
    item_ids: list[str] = Field(default_factory=list)
    note: str | None = None
    policy: list[PolicyTierSnapshot] = Field(default_factory=list)


class RefundSnapshot(BaseModel):
    ref: str
    booking_ref: str
    agency_id: str
    amount: Money
    status: Literal["initiated", "pending_supplier", "processing", "settled", "failed"]
    age_days: int
    initiated_at: UtcDatetime
    updated_at: UtcDatetime
    note: str | None = None


class PaymentSnapshot(BaseModel):
    ref: str
    booking_ref: str
    agency_id: str
    amount: Money
    status: Literal["captured", "refunded", "pending"]
    paid_at: UtcDatetime


class SideConversationSnapshot(BaseModel):
    id: str
    booking_ref: str
    agency_id: str
    supplier_id: str
    ticket_id: str | None = None
    subject: str
    status: Literal["open", "awaiting_supplier", "replied", "closed"]
    opened_at: UtcDatetime
    last_supplier_reply_at: UtcDatetime | None = None
    hours_since_supplier_reply: float | None = None


class PolicyRuleSnapshot(BaseModel):
    code: str
    title: str
    value: Any
    summary: str
    version: str = "kb_v1"


class SearchBookingsInput(_Input):
    query: str | None = None
    traveller_name: str | None = None
    city: str | None = None
    ref_partial: str | None = None


class SearchBookingsOutput(BaseModel):
    bookings: list[BookingSnapshot]


class GetBookingInput(_Input):
    booking_ref: str


class GetCancellationPolicyInput(_Input):
    booking_ref: str


class CancellationPolicyOutput(BaseModel):
    booking_ref: str
    policy_version: str
    tiers: list[PolicyTierSnapshot]
    current_tier: PolicyTierSnapshot
    lcd: UtcDatetime
    hours_until_check_in: float


class GetRefundsInput(_Input):
    booking_ref: str | None = None
    refund_ref: str | None = None


class RefundsOutput(BaseModel):
    refunds: list[RefundSnapshot]


class GetPaymentsInput(_Input):
    booking_ref: str


class PaymentsOutput(BaseModel):
    payments: list[PaymentSnapshot]


class ListSideConversationsInput(_Input):
    booking_ref: str | None = None
    ticket_id: str | None = None


class SideConversationsOutput(BaseModel):
    conversations: list[SideConversationSnapshot]


class ReconfirmBookingInput(_Input):
    booking_ref: str


class ReconfirmBookingOutput(BaseModel):
    booking_ref: str
    status: Literal["confirmed", "pending", "not_found"]
    hotel_confirmation_no: str | None = None
    supplier_id: str
    hotel: str


class GetPolicyRuleInput(_Input):
    code: str


class QuoteOperationInput(_Input):
    operation_type: OperationType
    booking_ref: str
    session_id: str | None = None
    ticket_id: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class QuoteOperationOutput(BaseModel):
    quote: LedgerQuote
    operation: LedgerOperation


class GetOperationInput(_Input):
    operation_id: str


class RecordConsentInput(_Input):
    operation_id: str
    consent_request_id: str
    quote_hash: str
    decision: Literal["approved", "declined"]


class ExecuteOperationInput(_Input):
    operation_id: str
    quote_hash: str


class VerifyOperationInput(_Input):
    operation_id: str


def compute_quote_hash(
    *,
    operation_type: OperationType,
    booking_ref: str,
    item_ids: list[str],
    breakdown: LedgerQuoteBreakdown,
    policy_version: str,
    policy_tier_label: str,
) -> str:
    canonical = {
        "booking_ref": booking_ref,
        "charge": breakdown.charge.amount_minor,
        "currency": breakdown.charge.currency,
        "fees": breakdown.fees.amount_minor,
        "item_ids": item_ids,
        "operation_type": operation_type,
        "policy_tier_label": policy_tier_label,
        "policy_version": policy_version,
        "refund": breakdown.refund.amount_minor,
        "waiver_applied": breakdown.waiver_applied,
    }
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _default_bookings() -> dict[str, BookingSnapshot]:
    base = now()
    items = [
        BookingSnapshot(
            ref="TBOH-418230",
            agency_id="agy_mns",
            travellers=["Anil Rao", "Meera Rao"],
            hotel="Azure Creek Hotel",
            city="Dubai",
            supplier_id="sup_azure_creek",
            nights=3,
            paid=Money(amount_minor=5_520_000),
            check_in=base + timedelta(hours=48),
            status="confirmed",
            item_ids=["bki_418230_1"],
            note="Flight SkyIndus SI 421 BOM-DXB, PNR Q7M4TZ",
            policy=[
                PolicyTierSnapshot(label="free", from_hours_before=72, charge=Money.zero()),
                PolicyTierSnapshot(label="1 night", from_hours_before=24, charge=Money(amount_minor=1_840_000)),
                PolicyTierSnapshot(label="100%", from_hours_before=0, charge=Money(amount_minor=5_520_000)),
            ],
        ),
        BookingSnapshot(
            ref="TBOH-415907",
            agency_id="agy_mns",
            travellers=["Rajesh Kapoor", "Sunita Kapoor"],
            hotel="Lotus Bay Resort",
            city="Phuket",
            supplier_id="sup_lotus_bay",
            nights=4,
            paid=Money(amount_minor=4_275_000),
            check_in=base - timedelta(days=9),
            status="cancelled",
            item_ids=["bki_415907_1"],
            note="Refund RF-77120 pending supplier",
            policy=[
                PolicyTierSnapshot(label="free", from_hours_before=72, charge=Money.zero()),
                PolicyTierSnapshot(label="100%", from_hours_before=0, charge=Money(amount_minor=4_275_000)),
            ],
        ),
        BookingSnapshot(
            ref="TBOH-421664",
            agency_id="agy_mns",
            travellers=["Lakshmi Iyer"],
            hotel="Harbourlight Hotel",
            city="Singapore",
            supplier_id="sup_harbourlight",
            nights=3,
            paid=Money(amount_minor=3_900_000),
            check_in=base + timedelta(days=30),
            status="confirmed",
            item_ids=["bki_421664_1"],
            note="Hotel confirmation HL-55102",
            policy=[
                PolicyTierSnapshot(label="free", from_hours_before=72, charge=Money.zero()),
                PolicyTierSnapshot(label="1 night", from_hours_before=24, charge=Money(amount_minor=1_300_000)),
                PolicyTierSnapshot(label="100%", from_hours_before=0, charge=Money(amount_minor=3_900_000)),
            ],
        ),
        BookingSnapshot(
            ref="TBOH-500101",
            agency_id="agy_bnr",
            travellers=["Vikram Nair", "Deepa Nair"],
            hotel="Palm Breeze Suites",
            city="Dubai",
            supplier_id="sup_azure_creek",
            nights=2,
            paid=Money(amount_minor=2_800_000),
            check_in=base + timedelta(days=5),
            status="confirmed",
            item_ids=["bki_500101_1"],
            policy=[
                PolicyTierSnapshot(label="free", from_hours_before=72, charge=Money.zero()),
                PolicyTierSnapshot(label="1 night", from_hours_before=24, charge=Money(amount_minor=1_400_000)),
                PolicyTierSnapshot(label="100%", from_hours_before=0, charge=Money(amount_minor=2_800_000)),
            ],
        ),
    ]
    return {b.ref: b for b in items}


def _default_refunds() -> dict[str, RefundSnapshot]:
    base = now()
    items = [
        RefundSnapshot(
            ref="RF-77120",
            booking_ref="TBOH-415907",
            agency_id="agy_mns",
            amount=Money(amount_minor=4_275_000),
            status="pending_supplier",
            age_days=9,
            initiated_at=base - timedelta(days=9),
            updated_at=base - timedelta(days=6),
            note="Awaiting supplier settlement from Lotus Bay Resort",
        ),
    ]
    return {r.ref: r for r in items}


def _default_side_conversations() -> dict[str, SideConversationSnapshot]:
    base = now()
    items = [
        SideConversationSnapshot(
            id="sc_415907_1",
            booking_ref="TBOH-415907",
            agency_id="agy_mns",
            supplier_id="sup_lotus_bay",
            ticket_id="OD-10988",
            subject="Refund RF-77120 settlement follow-up",
            status="awaiting_supplier",
            opened_at=base - timedelta(days=8),
            last_supplier_reply_at=base - timedelta(days=6),
            hours_since_supplier_reply=144.0,
        ),
    ]
    return {c.id: c for c in items}


def _default_reconfirmations() -> dict[str, str]:
    return {
        "TBOH-421664": "HL-55102",
    }


def _default_policy_rules() -> dict[str, PolicyRuleSnapshot]:
    items = [
        PolicyRuleSnapshot(
            code="refund.sla.days",
            title="Standard Refund SLA",
            value=7,
            summary="Supplier refunds should settle within 7 days of cancellation; escalate if overdue.",
            version="kb_v1",
        ),
        PolicyRuleSnapshot(
            code="waiver.force_majeure.airspace",
            title="Airspace Closure Force Majeure Waiver",
            value={"eligible": True, "requires_evidence": True},
            summary="Airline cancellations caused by airspace closure qualify for a supplier waiver request.",
            version="kb_v1",
        ),
        PolicyRuleSnapshot(
            code="supplier.silence.escalation_hours",
            title="Supplier Silence Escalation Threshold",
            value=48,
            summary="Escalate when a supplier has not replied to an open side conversation for over 48 hours.",
            version="kb_v1",
        ),
    ]
    return {r.code: r for r in items}


@dataclass
class StandinStore:
    bookings: dict[str, BookingSnapshot] = field(default_factory=_default_bookings)
    refunds: dict[str, RefundSnapshot] = field(default_factory=_default_refunds)
    side_conversations: dict[str, SideConversationSnapshot] = field(default_factory=_default_side_conversations)
    reconfirmations: dict[str, str] = field(default_factory=_default_reconfirmations)
    policy_rules: dict[str, PolicyRuleSnapshot] = field(default_factory=_default_policy_rules)
    operations: dict[str, LedgerOperation] = field(default_factory=dict)
    quote_idempotency: dict[tuple[str, str], QuoteOperationOutput] = field(default_factory=dict)
    execute_idempotency: dict[tuple[str, str], str] = field(default_factory=dict)
    execution_counts: dict[str, int] = field(default_factory=dict)

    def add_booking(self, booking: BookingSnapshot) -> None:
        self.bookings[booking.ref] = booking

    def add_refund(self, refund: RefundSnapshot) -> None:
        self.refunds[refund.ref] = refund

    def add_side_conversation(self, conversation: SideConversationSnapshot) -> None:
        self.side_conversations[conversation.id] = conversation

    def operations_for_session(self, session_id: str, agency_id: str | None) -> list[LedgerOperation]:
        return [
            op
            for op in self.operations.values()
            if op.session_id == session_id and (agency_id is None or op.agency_id == agency_id)
        ]

    def open_operations_for_booking(self, booking_ref: str, agency_id: str | None) -> list[LedgerOperation]:
        closed_states = {"verified", "failed", "compensated", "expired", "withdrawn"}
        return [
            op
            for op in self.operations.values()
            if op.booking_ref == booking_ref
            and op.state not in closed_states
            and (agency_id is None or op.agency_id == agency_id)
        ]

    def mark_operation_closed(
        self,
        operation_id: str,
        *,
        state: Literal["expired", "withdrawn"],
        actor: dict[str, Any],
        at: UtcDatetime,
        note: str | None = None,
    ) -> LedgerOperation | None:
        op = self.operations.get(operation_id)
        if op is None:
            return None
        if op.state in ("verified", "failed", "compensated", "expired", "withdrawn"):
            return op
        updated = op.model_copy(
            update={
                "state": state,
                "history": [*op.history, LedgerOperationHistory(state=state, at=at, actor=actor, note=note)],
            }
        )
        self.operations[operation_id] = updated
        return updated


@lru_cache
def standin_store() -> StandinStore:
    return StandinStore()


def _visible_booking(booking_ref: str) -> BookingSnapshot:
    ctx = tenancy.current()
    booking = standin_store().bookings.get(booking_ref)
    if booking is None:
        raise not_found("booking")
    if not ctx.is_staff and ctx.agency_id != booking.agency_id:
        raise not_found("booking")
    return booking


def _visible_operation(operation_id: str) -> LedgerOperation:
    ctx = tenancy.current()
    op = standin_store().operations.get(operation_id)
    if op is None:
        raise not_found("operation")
    if not ctx.is_staff and ctx.agency_id != op.agency_id:
        raise not_found("operation")
    return op


def _resolve_tier(booking: BookingSnapshot, at: UtcDatetime) -> tuple[PolicyTierSnapshot, float]:
    hours = (booking.check_in - at).total_seconds() / 3600.0
    ordered = sorted(booking.policy, key=lambda t: t.from_hours_before, reverse=True)
    for tier in ordered:
        if hours >= tier.from_hours_before:
            return tier, hours
    if ordered:
        return ordered[-1], hours
    return PolicyTierSnapshot(label="100%", from_hours_before=0, charge=booking.paid), hours


def _quote_valid_until(booking: BookingSnapshot, at: UtcDatetime) -> UtcDatetime:
    """Contract §8.6: min(quote_time + 30 min, next policy tier boundary)."""
    default_expiry = at + timedelta(minutes=30)
    future_boundaries = [
        booking.check_in - timedelta(hours=tier.from_hours_before)
        for tier in booking.policy
        if (booking.check_in - timedelta(hours=tier.from_hours_before)) > at
    ]
    return min([default_expiry, *future_boundaries])


async def _search_bookings(ctx: ToolContext, data: SearchBookingsInput) -> ToolOutput[SearchBookingsOutput]:
    tenant = tenancy.current()
    matches: list[BookingSnapshot] = []
    for booking in standin_store().bookings.values():
        if not tenant.is_staff and booking.agency_id != tenant.agency_id:
            continue
        if data.ref_partial and data.ref_partial.lower() not in booking.ref.lower():
            continue
        if data.city and data.city.lower() not in booking.city.lower():
            continue
        if data.traveller_name:
            needle = data.traveller_name.lower()
            if not any(needle in t.lower() for t in booking.travellers):
                continue
        if data.query:
            q = data.query.lower()
            haystack = " ".join([booking.ref, booking.hotel, booking.city, *booking.travellers]).lower()
            if q not in haystack:
                continue
        matches.append(booking)
    sources = [
        SourceRef(kind="booking_system", ref=b.ref, label=f"Booking {b.ref} ({b.hotel})", as_of=ctx.now)
        for b in matches
    ]
    return ToolOutput(
        data=SearchBookingsOutput(bookings=matches),
        summary=f"Found {len(matches)} booking(s) for agency",
        sources=sources,
    )


async def _get_booking(ctx: ToolContext, data: GetBookingInput) -> ToolOutput[BookingSnapshot]:
    booking = _visible_booking(data.booking_ref)
    source = SourceRef(
        kind="booking_system", ref=booking.ref, label=f"Booking {booking.ref} ({booking.hotel})", as_of=ctx.now
    )
    return ToolOutput(
        data=booking,
        summary=f"Loaded booking {booking.ref}: {booking.hotel}, {booking.city} ({booking.status})",
        sources=[source],
    )


async def _get_cancellation_policy(
    ctx: ToolContext, data: GetCancellationPolicyInput
) -> ToolOutput[CancellationPolicyOutput]:
    booking = _visible_booking(data.booking_ref)
    current_tier, hours = _resolve_tier(booking, ctx.now)
    free_tiers = [t for t in booking.policy if t.charge.amount_minor == 0]
    free_hours = max((t.from_hours_before for t in free_tiers), default=72)
    lcd = booking.check_in - timedelta(hours=free_hours)
    policy_out = CancellationPolicyOutput(
        booking_ref=booking.ref,
        policy_version="pol_v1",
        tiers=booking.policy,
        current_tier=current_tier,
        lcd=lcd,
        hours_until_check_in=round(hours, 2),
    )
    source = SourceRef(
        kind="booking_system",
        ref=booking.ref,
        label=f"Cancellation policy for {booking.ref} ({current_tier.label})",
        as_of=ctx.now,
    )
    return ToolOutput(
        data=policy_out,
        summary=(
            f"Policy for {booking.ref}: current tier '{current_tier.label}', "
            f"charge {current_tier.charge.amount_minor} paise"
        ),
        sources=[source],
    )


async def _get_refunds(ctx: ToolContext, data: GetRefundsInput) -> ToolOutput[RefundsOutput]:
    tenant = tenancy.current()
    matches: list[RefundSnapshot] = []
    for refund in standin_store().refunds.values():
        if not tenant.is_staff and refund.agency_id != tenant.agency_id:
            continue
        if data.booking_ref and refund.booking_ref != data.booking_ref:
            continue
        if data.refund_ref and refund.ref != data.refund_ref:
            continue
        matches.append(refund)
    sources = [
        SourceRef(
            kind="booking_system",
            ref=r.ref,
            label=f"Refund {r.ref} ({r.status}, {r.age_days}d)",
            as_of=ctx.now,
        )
        for r in matches
    ]
    return ToolOutput(
        data=RefundsOutput(refunds=matches),
        summary=f"Found {len(matches)} refund(s)" + (f" for {data.booking_ref}" if data.booking_ref else ""),
        sources=sources,
    )


async def _get_payments(ctx: ToolContext, data: GetPaymentsInput) -> ToolOutput[PaymentsOutput]:
    booking = _visible_booking(data.booking_ref)
    payment = PaymentSnapshot(
        ref=f"PAY-{booking.ref[-6:]}",
        booking_ref=booking.ref,
        agency_id=booking.agency_id,
        amount=booking.paid,
        status="refunded" if booking.status == "cancelled" else "captured",
        paid_at=booking.check_in - timedelta(days=14),
    )
    source = SourceRef(
        kind="booking_system",
        ref=payment.ref,
        label=f"Payment {payment.ref} for {booking.ref}",
        as_of=ctx.now,
    )
    return ToolOutput(
        data=PaymentsOutput(payments=[payment]),
        summary=(
            f"Loaded payment {payment.ref} for {booking.ref}: {payment.amount.amount_minor} paise ({payment.status})"
        ),
        sources=[source],
    )


async def _list_side_conversations(
    ctx: ToolContext, data: ListSideConversationsInput
) -> ToolOutput[SideConversationsOutput]:
    tenant = tenancy.current()
    matches: list[SideConversationSnapshot] = []
    for conv in standin_store().side_conversations.values():
        if not tenant.is_staff and conv.agency_id != tenant.agency_id:
            continue
        if data.booking_ref and conv.booking_ref != data.booking_ref:
            continue
        if data.ticket_id and conv.ticket_id != data.ticket_id:
            continue
        matches.append(conv)
    sources = [
        SourceRef(
            kind="supplier_system",
            ref=c.id,
            label=f"Side conversation {c.id} ({c.status})",
            as_of=ctx.now,
        )
        for c in matches
    ]
    return ToolOutput(
        data=SideConversationsOutput(conversations=matches),
        summary=f"Found {len(matches)} side conversation(s)" + (f" for {data.booking_ref}" if data.booking_ref else ""),
        sources=sources,
    )


async def _reconfirm_booking(ctx: ToolContext, data: ReconfirmBookingInput) -> ToolOutput[ReconfirmBookingOutput]:
    booking = _visible_booking(data.booking_ref)
    conf_no = standin_store().reconfirmations.get(booking.ref)
    if conf_no is None and booking.note:
        match = _HOTEL_CONF_RE.search(booking.note)
        if match:
            conf_no = match.group(0)
    if booking.status == "confirmed":
        hotel_conf: str | None = conf_no or f"CONF-{booking.ref[-6:]}"
        status: Literal["confirmed", "pending", "not_found"] = "confirmed"
    else:
        hotel_conf = conf_no
        status = "pending"
    out = ReconfirmBookingOutput(
        booking_ref=booking.ref,
        status=status,
        hotel_confirmation_no=hotel_conf,
        supplier_id=booking.supplier_id,
        hotel=booking.hotel,
    )
    source = SourceRef(
        kind="supplier_system",
        ref=hotel_conf or booking.ref,
        label=f"Supplier reconfirmation for {booking.ref} ({hotel_conf or status})",
        as_of=ctx.now,
    )
    return ToolOutput(
        data=out,
        summary=f"Reconfirmed {booking.ref} with {booking.hotel}: {status}"
        + (f" ({hotel_conf})" if hotel_conf else ""),
        sources=[source],
    )


async def _get_policy_rule(ctx: ToolContext, data: GetPolicyRuleInput) -> ToolOutput[PolicyRuleSnapshot]:
    rule = standin_store().policy_rules.get(data.code)
    if rule is None:
        raise not_found("policy_rule")
    source = SourceRef(
        kind="policy_kb",
        ref=rule.code,
        label=f"Policy rule {rule.code} ({rule.version})",
        as_of=ctx.now,
    )
    return ToolOutput(
        data=rule,
        summary=f"Policy rule {rule.code} = {rule.value!r} ({rule.version})",
        sources=[source],
    )


async def _quote_operation(ctx: ToolContext, data: QuoteOperationInput) -> ToolOutput[QuoteOperationOutput]:
    booking = _visible_booking(data.booking_ref)
    scope = booking.agency_id
    idem_key = (scope, ctx.idempotency_key)
    existing = standin_store().quote_idempotency.get(idem_key)
    if existing is not None:
        return ToolOutput(
            data=existing,
            summary=f"Reused quote {existing.quote.id} for {booking.ref}",
            sources=[
                SourceRef(
                    kind="opsdesk_ledger",
                    ref=existing.quote.id,
                    label=f"Quote {existing.quote.id} for {booking.ref}",
                    as_of=ctx.now,
                )
            ],
        )

    current_tier, _ = _resolve_tier(booking, ctx.now)
    raw_waiver = data.params.get("waiver_applied") or data.params.get("waiver_id")
    waiver_applied: str | None = str(raw_waiver) if raw_waiver else None
    charge = Money.zero() if waiver_applied else current_tier.charge
    refund_minor = max(0, booking.paid.amount_minor - charge.amount_minor)
    breakdown = LedgerQuoteBreakdown(
        charge=charge,
        refund=Money(amount_minor=refund_minor),
        fees=Money.zero(),
        waiver_applied=waiver_applied,
    )
    policy_version = "pol_v1"
    quote_hash = compute_quote_hash(
        operation_type=data.operation_type,
        booking_ref=booking.ref,
        item_ids=booking.item_ids,
        breakdown=breakdown,
        policy_version=policy_version,
        policy_tier_label=current_tier.label,
    )
    conditions_text = str(data.params.get("conditions_text") or f"Policy tier: {current_tier.label}")
    quote = LedgerQuote(
        id=new_id("qte"),
        operation_type=data.operation_type,
        booking_ref=booking.ref,
        item_ids=list(booking.item_ids),
        params=dict(data.params),
        breakdown=breakdown,
        policy_version=policy_version,
        policy_tier_label=current_tier.label,
        conditions_text=conditions_text,
        valid_until=_quote_valid_until(booking, ctx.now),
        quote_hash=quote_hash,
        created_at=ctx.now,
    )
    actor = ActorRef.from_principal(ctx.principal).model_dump()
    op = LedgerOperation(
        id=new_id("opn"),
        ticket_id=data.ticket_id,
        session_id=data.session_id or ctx.session_id,
        agency_id=booking.agency_id,
        type=data.operation_type,
        booking_ref=booking.ref,
        state="awaiting_consent",
        quote=quote,
        created_by=actor,
        history=[
            LedgerOperationHistory(state="proposed", at=ctx.now, actor=actor),
            LedgerOperationHistory(state="quoted", at=ctx.now, actor=actor),
            LedgerOperationHistory(state="awaiting_consent", at=ctx.now, actor=actor),
        ],
    )
    standin_store().operations[op.id] = op
    out = QuoteOperationOutput(quote=quote, operation=op)
    standin_store().quote_idempotency[idem_key] = out
    return ToolOutput(
        data=out,
        summary=f"Quoted {data.operation_type} for {booking.ref}: charge {charge.amount_minor} paise",
        sources=[
            SourceRef(
                kind="opsdesk_ledger",
                ref=quote.id,
                label=f"Ledger quote {quote.id} ({current_tier.label})",
                as_of=ctx.now,
            )
        ],
    )


async def _get_operation(ctx: ToolContext, data: GetOperationInput) -> ToolOutput[LedgerOperation]:
    op = _visible_operation(data.operation_id)
    return ToolOutput(
        data=op,
        summary=f"Operation {op.id} on {op.booking_ref} is {op.state}",
        sources=[SourceRef(kind="opsdesk_ledger", ref=op.id, label=f"Operation {op.id} ({op.state})", as_of=ctx.now)],
    )


async def _record_consent(ctx: ToolContext, data: RecordConsentInput) -> ToolOutput[LedgerOperation]:
    op = _visible_operation(data.operation_id)
    if data.quote_hash != op.quote.quote_hash:
        raise ProblemError("consent_mismatch", detail="The quote changed; review the new quote before deciding.")
    if op.quote.valid_until < ctx.now:
        actor = ActorRef.from_principal(ctx.principal).model_dump()
        standin_store().mark_operation_closed(
            op.id, state="expired", actor=actor, at=ctx.now, note="Quote expired before consent"
        )
        raise ProblemError("quote_expired", detail="The quote has expired; request a fresh quote.")

    if data.decision == "approved":
        if op.state in ("consented", "executing", "submitted", "confirmed", "verified"):
            return ToolOutput(
                data=op,
                summary=f"Consent already approved for {op.id}",
                sources=[SourceRef(kind="opsdesk_ledger", ref=op.id, label=f"Operation {op.id}", as_of=ctx.now)],
            )
        if op.state != "awaiting_consent":
            raise ProblemError("invalid_transition", detail=f"Cannot approve consent in state {op.state}.")
        actor = ActorRef.from_principal(ctx.principal).model_dump()
        updated = op.model_copy(
            update={
                "state": "consented",
                "consent_id": data.consent_request_id,
                "history": [*op.history, LedgerOperationHistory(state="consented", at=ctx.now, actor=actor)],
            }
        )
    else:
        if op.state == "withdrawn":
            return ToolOutput(
                data=op,
                summary=f"Consent already declined for {op.id}",
                sources=[SourceRef(kind="opsdesk_ledger", ref=op.id, label=f"Operation {op.id}", as_of=ctx.now)],
            )
        if op.state != "awaiting_consent":
            raise ProblemError("invalid_transition", detail=f"Cannot decline consent in state {op.state}.")
        actor = ActorRef.from_principal(ctx.principal).model_dump()
        updated = op.model_copy(
            update={
                "state": "withdrawn",
                "history": [*op.history, LedgerOperationHistory(state="withdrawn", at=ctx.now, actor=actor)],
            }
        )

    standin_store().operations[op.id] = updated
    return ToolOutput(
        data=updated,
        summary=f"Consent {data.decision} recorded for {op.id} ({updated.state})",
        sources=[SourceRef(kind="opsdesk_ledger", ref=op.id, label=f"Operation {op.id}", as_of=ctx.now)],
    )


async def _execute_operation(ctx: ToolContext, data: ExecuteOperationInput) -> ToolOutput[LedgerOperation]:
    op = _visible_operation(data.operation_id)
    idem_key = (op.agency_id, ctx.idempotency_key)
    prior_id = standin_store().execute_idempotency.get(idem_key)
    if prior_id is not None:
        existing = _visible_operation(prior_id)
        return ToolOutput(
            data=existing,
            summary=f"Idempotent replay of execution for {existing.id} ({existing.state})",
            sources=[
                SourceRef(kind="opsdesk_ledger", ref=existing.id, label=f"Operation {existing.id}", as_of=ctx.now)
            ],
        )

    if op.state in ("confirmed", "verified"):
        return ToolOutput(
            data=op,
            summary=f"Operation {op.id} already {op.state}; skipped duplicate execution",
            sources=[SourceRef(kind="opsdesk_ledger", ref=op.id, label=f"Operation {op.id}", as_of=ctx.now)],
        )
    if op.state in ("withdrawn", "expired", "failed"):
        raise ProblemError("invalid_transition", detail=f"Cannot execute operation in state {op.state}.")
    if op.state != "consented" or op.consent_id is None:
        raise ProblemError("consent_required", detail="Operation requires approved consent before execution.")
    if data.quote_hash != op.quote.quote_hash:
        raise ProblemError("consent_mismatch", detail="Quote hash does not match consented quote.")
    if op.quote.valid_until < ctx.now:
        raise ProblemError("quote_expired", detail="Quote has expired; cannot execute.")

    actor = ActorRef.from_principal(ctx.principal).model_dump()
    ext_ref = f"CXL-{op.booking_ref[-6:]}"
    updated = op.model_copy(
        update={
            "state": "confirmed",
            "external_ref": ext_ref,
            "attempts": op.attempts + 1,
            "history": [
                *op.history,
                LedgerOperationHistory(state="executing", at=ctx.now, actor=actor),
                LedgerOperationHistory(state="submitted", at=ctx.now, actor=actor),
                LedgerOperationHistory(state="confirmed", at=ctx.now, actor=actor, note=f"External ref {ext_ref}"),
            ],
        }
    )
    standin_store().operations[op.id] = updated
    standin_store().execute_idempotency[idem_key] = updated.id
    standin_store().execution_counts[op.id] = standin_store().execution_counts.get(op.id, 0) + 1
    return ToolOutput(
        data=updated,
        summary=f"Executed {op.type} on {op.booking_ref}; confirmed ({ext_ref})",
        sources=[SourceRef(kind="opsdesk_ledger", ref=op.id, label=f"Operation {op.id} confirmed", as_of=ctx.now)],
    )


async def _verify_operation(ctx: ToolContext, data: VerifyOperationInput) -> ToolOutput[LedgerOperation]:
    op = _visible_operation(data.operation_id)
    if op.state == "verified":
        return ToolOutput(
            data=op,
            summary=f"Operation {op.id} on {op.booking_ref} already verified",
            sources=[
                SourceRef(kind="booking_system", ref=op.booking_ref, label=f"Booking {op.booking_ref}", as_of=ctx.now)
            ],
        )
    if op.state != "confirmed":
        raise ProblemError("invalid_transition", detail=f"Cannot verify operation in state {op.state}.")

    booking = _visible_booking(op.booking_ref)
    if op.type in ("cancel_booking", "cancel_item"):
        standin_store().bookings[booking.ref] = booking.model_copy(update={"status": "cancelled"})

    actor = ActorRef.from_principal(ctx.principal).model_dump()
    updated = op.model_copy(
        update={
            "state": "verified",
            "history": [
                *op.history,
                LedgerOperationHistory(state="verified", at=ctx.now, actor=actor, note="Independent booking read-back"),
            ],
        }
    )
    standin_store().operations[op.id] = updated
    return ToolOutput(
        data=updated,
        summary=f"Verified {op.type} on {op.booking_ref}; booking status is cancelled",
        sources=[
            SourceRef(
                kind="booking_system",
                ref=op.booking_ref,
                label=f"Booking {op.booking_ref} verified cancelled",
                as_of=ctx.now,
            )
        ],
    )


STANDIN_TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="travel.search_bookings",
        description="Search bookings belonging to the principal's agency by traveller, city, or partial ref.",
        input_model=SearchBookingsInput,
        output_model=SearchBookingsOutput,
        side_effect="read",
        allowed_roles=ROLES,
        idempotent=True,
        model_visible=True,
        source_kind="booking_system",
        owner="M3",
        handler=guarded(ROLES, _search_bookings),
    ),
    ToolSpec(
        name="travel.get_booking",
        description="Load a booking snapshot by reference for the principal's agency.",
        input_model=GetBookingInput,
        output_model=BookingSnapshot,
        side_effect="read",
        allowed_roles=ROLES,
        idempotent=True,
        model_visible=True,
        source_kind="booking_system",
        owner="M3",
        handler=guarded(ROLES, _get_booking),
    ),
    ToolSpec(
        name="travel.get_cancellation_policy",
        description="Read cancellation policy tiers, current tier at now(), and last cancellation date.",
        input_model=GetCancellationPolicyInput,
        output_model=CancellationPolicyOutput,
        side_effect="read",
        allowed_roles=ROLES,
        idempotent=True,
        model_visible=True,
        source_kind="booking_system",
        owner="M3",
        handler=guarded(ROLES, _get_cancellation_policy),
    ),
    ToolSpec(
        name="travel.get_refunds",
        description="Read refund records for a booking or refund reference, scoped to the principal's agency.",
        input_model=GetRefundsInput,
        output_model=RefundsOutput,
        side_effect="read",
        allowed_roles=ROLES,
        idempotent=True,
        model_visible=True,
        source_kind="booking_system",
        owner="M3",
        handler=guarded(ROLES, _get_refunds),
    ),
    ToolSpec(
        name="travel.get_payments",
        description="Read payment records for a booking, scoped to the principal's agency.",
        input_model=GetPaymentsInput,
        output_model=PaymentsOutput,
        side_effect="read",
        allowed_roles=ROLES,
        idempotent=True,
        model_visible=True,
        source_kind="booking_system",
        owner="M3",
        handler=guarded(ROLES, _get_payments),
    ),
    ToolSpec(
        name="supply.list_side_conversations",
        description="List supplier side conversations for a booking or ticket, scoped to the principal's agency.",
        input_model=ListSideConversationsInput,
        output_model=SideConversationsOutput,
        side_effect="read",
        allowed_roles=ROLES,
        idempotent=True,
        model_visible=True,
        source_kind="supplier_system",
        owner="M3",
        handler=guarded(ROLES, _list_side_conversations),
    ),
    ToolSpec(
        name="supply.reconfirm_booking",
        description="Reconfirm a booking with the supplier and return the hotel confirmation number.",
        input_model=ReconfirmBookingInput,
        output_model=ReconfirmBookingOutput,
        side_effect="read",
        allowed_roles=ROLES,
        idempotent=True,
        model_visible=True,
        source_kind="supplier_system",
        owner="M3",
        handler=guarded(ROLES, _reconfirm_booking),
    ),
    ToolSpec(
        name="knowledge.get_policy_rule",
        description="Read an authoritative operations policy rule from the knowledge base by code.",
        input_model=GetPolicyRuleInput,
        output_model=PolicyRuleSnapshot,
        side_effect="read",
        allowed_roles=ROLES,
        idempotent=True,
        model_visible=True,
        source_kind="policy_kb",
        owner="M2",
        handler=guarded(ROLES, _get_policy_rule),
    ),
    ToolSpec(
        name="transactions.quote_operation",
        description="Create a ledger Quote and awaiting_consent Operation for a proposed booking operation.",
        input_model=QuoteOperationInput,
        output_model=QuoteOperationOutput,
        side_effect="propose",
        allowed_roles=ROLES,
        idempotent=True,
        model_visible=True,
        source_kind="opsdesk_ledger",
        owner="M3",
        handler=guarded(ROLES, _quote_operation),
    ),
    ToolSpec(
        name="transactions.get_operation",
        description="Read an existing ledger Operation by id.",
        input_model=GetOperationInput,
        output_model=LedgerOperation,
        side_effect="read",
        allowed_roles=ROLES,
        idempotent=True,
        model_visible=True,
        source_kind="opsdesk_ledger",
        owner="M3",
        handler=guarded(ROLES, _get_operation),
    ),
    ToolSpec(
        name="transactions.record_consent",
        description="Record an approved or declined consent decision against an operation's quote_hash.",
        input_model=RecordConsentInput,
        output_model=LedgerOperation,
        side_effect="write",
        allowed_roles=ROLES,
        idempotent=True,
        model_visible=False,
        source_kind="opsdesk_ledger",
        owner="M3",
        handler=guarded(ROLES, _record_consent),
    ),
    ToolSpec(
        name="transactions.execute_operation",
        description="Execute a consented operation once per idempotency key.",
        input_model=ExecuteOperationInput,
        output_model=LedgerOperation,
        side_effect="transact",
        requires_consent=True,
        allowed_roles=ROLES,
        idempotent=True,
        model_visible=False,
        source_kind="opsdesk_ledger",
        owner="M3",
        handler=guarded(ROLES, _execute_operation),
    ),
    ToolSpec(
        name="transactions.verify_operation",
        description="Independently verify a confirmed operation and mark the booking cancelled.",
        input_model=VerifyOperationInput,
        output_model=LedgerOperation,
        side_effect="read",
        allowed_roles=ROLES,
        idempotent=True,
        model_visible=True,
        source_kind="booking_system",
        owner="M3",
        handler=guarded(ROLES, _verify_operation),
    ),
)


def tools_for_runtime() -> Mapping[str, ToolSpec]:
    # shortcut: stand-ins for M3's travel/supply/transactions and M2's knowledge tools until those modules ship
    merged = dict(registry.registry())
    for spec in STANDIN_TOOLS:
        if spec.name not in merged:
            merged[spec.name] = spec
    return merged
