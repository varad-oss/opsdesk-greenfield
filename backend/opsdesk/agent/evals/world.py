"""Stand-in WorldApplier for scripted and eval runs: seeds bookings, refunds, and model-failure hooks."""

from __future__ import annotations

from datetime import timedelta

from opsdesk.agent.evals.scenario import BookingFixture, DocumentFixture, FlightFixture, RefundFixture, World
from opsdesk.agent.standins import (
    BookingSnapshot,
    DocType,
    DocumentRecord,
    FlightStatusSnapshot,
    PolicyTierSnapshot,
    RefundSnapshot,
    standin_store,
)
from opsdesk.ai.public import clear_failed_purposes, fail_purposes
from opsdesk.core import jobs
from opsdesk.core.money import Money
from opsdesk.core.time import frozen, now

_DOC_KIND_TO_TYPE: dict[str, DocType] = {
    "airline_notice": "airline_cancellation_notice",
    "medical_certificate": "medical_certificate",
    "voucher": "hotel_voucher",
    "invoice": "invoice",
    "passport_copy_redacted": "passport_bio_page",
    "other": "other",
}


_MAX_JOBS_PER_ADVANCE = 50


def _to_document_record(doc: DocumentFixture, agency_id: str) -> DocumentRecord:
    import hashlib

    raw_bytes = doc.text.encode("utf-8")
    return DocumentRecord(
        id=doc.id,
        agency_id=agency_id,
        uploaded_by="usr_priya",
        filename=f"{doc.id}.pdf",
        mime="application/pdf",
        size_bytes=len(raw_bytes),
        sha256=hashlib.sha256(raw_bytes).hexdigest(),
        status="uploaded",
        doc_type_hint=_DOC_KIND_TO_TYPE.get(doc.kind, "other"),
        raw_text=doc.text,
        created_at=now(),
    )


def _build_policy_tiers(booking: BookingFixture) -> list[PolicyTierSnapshot]:
    if not booking.policy:
        return [
            PolicyTierSnapshot(label="free", from_hours_before=72, charge=Money.zero()),
            PolicyTierSnapshot(label="100%", from_hours_before=0, charge=Money(amount_minor=booking.paid.amount_minor)),
        ]

    ordered = sorted(booking.policy, key=lambda t: t.from_hours_before, reverse=True)
    snapshots: list[PolicyTierSnapshot] = []

    if ordered[0].charge.amount_minor > 0:
        snapshots.append(
            PolicyTierSnapshot(
                label="free",
                from_hours_before=ordered[0].from_hours_before,
                charge=Money.zero(),
            )
        )

    for idx, tier in enumerate(ordered):
        lower_bound = ordered[idx + 1].from_hours_before if idx + 1 < len(ordered) else 0
        if tier.charge.amount_minor == 0:
            label = "free"
        elif tier.charge.amount_minor >= booking.paid.amount_minor:
            label = "100%"
        else:
            label = f"within {tier.from_hours_before}h"
        snapshots.append(
            PolicyTierSnapshot(
                label=label,
                from_hours_before=lower_bound,
                charge=Money(amount_minor=tier.charge.amount_minor),
            )
        )

    return snapshots


def _to_booking_snapshot(booking: BookingFixture) -> BookingSnapshot:
    # Add a 30s buffer so exact integer hour boundaries (e.g. 72h, 24h) do not drift below threshold
    # between world seeding and policy evaluation.
    check_in = now() + timedelta(hours=booking.check_in_offset_hours, seconds=30)
    return BookingSnapshot(
        ref=booking.ref,
        agency_id=booking.agency_id,
        travellers=list(booking.travellers),
        hotel=booking.hotel,
        city=booking.city,
        supplier_id=booking.supplier_id,
        nights=booking.nights,
        paid=Money(amount_minor=booking.paid.amount_minor),
        check_in=check_in,
        status=booking.status,
        item_ids=[f"bki_{booking.ref[-6:]}_1"],
        note=booking.note,
        policy=_build_policy_tiers(booking),
    )


def _to_refund_snapshot(refund: RefundFixture, agency_id: str) -> RefundSnapshot:
    base = now()
    initiated = base - timedelta(days=refund.age_days)
    return RefundSnapshot(
        ref=refund.ref,
        booking_ref=refund.booking_ref,
        agency_id=agency_id,
        amount=Money(amount_minor=refund.amount.amount_minor),
        status=refund.status,
        age_days=refund.age_days,
        initiated_at=initiated,
        updated_at=initiated,
    )


def _to_flight_snapshot(flight: FlightFixture) -> FlightStatusSnapshot:
    flight_date = (now() + timedelta(days=flight.date_offset_days)).date().isoformat()
    return FlightStatusSnapshot(
        carrier=flight.carrier.strip().upper(),
        number=flight.number.strip(),
        date=flight_date,
        status=flight.status,
        reason=flight.reason,
        rebooking_options=[],
    )


class StandinWorld:
    """Applies booking, refund, flight, and model-failure overrides to the stand-in store and AI gateway."""

    def __init__(self) -> None:
        self._elapsed: timedelta = timedelta()

    async def apply(self, world: World) -> list[str]:
        self._elapsed = timedelta()
        clear_failed_purposes()
        store = standin_store()
        for booking in world.bookings:
            store.add_booking(_to_booking_snapshot(booking))

        for refund in world.refunds:
            linked = store.bookings.get(refund.booking_ref)
            agency_id = linked.agency_id if linked is not None else "agy_mns"
            store.add_refund(_to_refund_snapshot(refund, agency_id))

        for flight in world.flights:
            store.add_flight(_to_flight_snapshot(flight))

        if world.supplier_behaviour:
            for supplier_id, mode in world.supplier_behaviour.items():
                store.set_supplier_behaviour(supplier_id, mode)

        if world.model_failures:
            fail_purposes(world.model_failures)

        if world.documents:
            default_agency = world.bookings[0].agency_id if world.bookings else "agy_mns"
            for doc in world.documents:
                store.add_document(_to_document_record(doc, default_agency))

        return []

    async def advance(self, hours: float) -> list[str]:
        """Run every job that falls due in the next `hours` (accumulating across multiple wait_hours turns)."""
        self._elapsed += timedelta(hours=hours)
        ran = 0
        with frozen(now() + self._elapsed):
            while ran < _MAX_JOBS_PER_ADVANCE and await jobs.run_next_job():
                ran += 1
        return [f"StandinWorld: advanced the clock {hours:g}h and ran {ran} due job(s)"]

    async def reset(self) -> None:
        self._elapsed = timedelta()
        clear_failed_purposes()
        standin_store.cache_clear()
