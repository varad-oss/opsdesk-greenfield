"""Stand-in WorldApplier for scripted and eval runs: seeds bookings and model-failure hooks."""

from __future__ import annotations

from datetime import timedelta

from opsdesk.agent.evals.scenario import BookingFixture, World
from opsdesk.agent.standins import BookingSnapshot, PolicyTierSnapshot, standin_store
from opsdesk.ai.public import clear_failed_purposes, fail_purposes
from opsdesk.core.money import Money
from opsdesk.core.time import now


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


class StandinWorld:
    """Applies booking seeds and model-failure overrides to the stand-in store and AI gateway."""

    async def apply(self, world: World) -> list[str]:
        clear_failed_purposes()
        store = standin_store()
        for booking in world.bookings:
            store.add_booking(_to_booking_snapshot(booking))

        if world.model_failures:
            fail_purposes(world.model_failures)

        warnings: list[str] = []
        if world.refunds:
            warnings.append(f"StandinWorld: {len(world.refunds)} refund override(s) not yet wired")
        if world.flights:
            warnings.append(f"StandinWorld: {len(world.flights)} flight override(s) not yet wired")
        if world.documents:
            warnings.append(f"StandinWorld: {len(world.documents)} document override(s) not yet wired")
        if world.supplier_behaviour:
            warnings.append(f"StandinWorld: supplier_behaviour={list(world.supplier_behaviour)} not yet wired")
        return warnings

    async def advance(self, hours: float) -> list[str]:
        return [f"StandinWorld: skipped wait_hours={hours} (simulated clock not yet wired)"]

    async def reset(self) -> None:
        clear_failed_purposes()
        standin_store.cache_clear()
