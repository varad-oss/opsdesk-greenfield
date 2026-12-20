"""Deterministic, synthetic hotel inventory and travel facts shared by the seed and fake."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from opsdesk.core.money import Money
from opsdesk.core.tenancy import Region
from opsdesk.core.types import SourceRef
from opsdesk.travel.schemas import (
    AdvisoryRecord,
    Booking,
    BookingItem,
    FlightRecord,
    Hotel,
    Payment,
    PolicyTerms,
    PolicyTier,
    Refund,
    RefundEvent,
    Traveller,
    TravelSection,
)


def flagship_travel(t0: datetime) -> TravelSection:
    data = TravelSection(bookings=[], policies=[], payments=[], refunds=[], flights=[], advisories=[])

    def stay(
        key: str,
        agency: str,
        names: list[str],
        supplier: str,
        name: str,
        city: str,
        country: str,
        region: Region,
        tz: str,
        days: int,
        nights: int,
        amount: int,
        *,
        cancelled: bool = False,
        notes: str | None = None,
    ) -> None:
        arrival = (t0.astimezone(ZoneInfo(tz)) + timedelta(days=days)).replace(
            hour=14, minute=0, second=0, microsecond=0
        )
        total = Money.rupees(amount)
        ref = f"TBOH-{key}"
        hotel = Hotel(
            name=name,
            city=city,
            country=country,
            region=region,
            timezone=tz,
            nights=nights,
            room_type="Deluxe",
            board="Breakfast included",
        )
        item = BookingItem(
            id=f"bki_{key}_1",
            type="hotel",
            supplier_id=supplier,
            hotel=hotel,
            check_in=arrival.date(),
            check_in_at=arrival,
            check_out=arrival.date() + timedelta(days=nights),
            price=total,
            status="cancelled" if cancelled else "confirmed",
            refundable=True,
        )
        travellers = [
            Traveller(id=f"trv_{key}_{i}", full_name=person, type="adult" if i < 2 else "child")
            for i, person in enumerate(names)
        ]
        booked = t0 - timedelta(days=21)
        data.bookings.append(
            Booking(
                id=f"bkg_{key}",
                booking_ref=ref,
                agency_id=agency,
                status="cancelled" if cancelled else "confirmed",
                lead_traveller=names[0],
                travellers=travellers,
                items=[item],
                total=total,
                paid=total,
                created_at=booked,
                agency_notes=notes,
            )
        )
        data.payments.append(
            Payment(id=f"pay_{key}", booking_ref=ref, amount=total, method="wallet", status="captured", at=booked)
        )
        data.policies.append(
            PolicyTerms(
                id=f"pol_{key}",
                booking_item_id=item.id,
                version="v1",
                timezone=tz,
                tiers=[
                    PolicyTier(
                        from_hours_before_check_in=99999,
                        to_hours_before_check_in=72,
                        charge_type="none",
                        value=0,
                        label="Free cancellation",
                    ),
                    PolicyTier(
                        from_hours_before_check_in=72,
                        to_hours_before_check_in=24,
                        charge_type="nights",
                        value=1,
                        label="1 night",
                    ),
                    PolicyTier(from_hours_before_check_in=24, charge_type="percent", value=100, label="100%"),
                ],
            )
        )

    stay(
        "418230",
        "agy_mns",
        ["Anil Rao", "Meera Rao"],
        "sup_azure_creek",
        "Azure Creek Hotel",
        "Dubai",
        "United Arab Emirates",
        "middle_east",
        "Asia/Dubai",
        2,
        3,
        55200,
        notes="SkyIndus SI 421 BOM-DXB, PNR Q7M4TZ",
    )
    stay(
        "415907",
        "agy_mns",
        ["Neel Kapoor", "Reva Kapoor", "Dev Kapoor", "Pari Kapoor"],
        "sup_lotus_bay",
        "Lotus Bay Resort",
        "Phuket",
        "Thailand",
        "southeast_asia",
        "Asia/Bangkok",
        -5,
        3,
        42750,
        cancelled=True,
    )
    stay(
        "421664",
        "agy_mns",
        ["Lakshmi Iyer"],
        "sup_harbourlight",
        "Harbourlight Hotel",
        "Singapore",
        "Singapore",
        "southeast_asia",
        "Asia/Singapore",
        30,
        2,
        28600,
    )
    stay(
        "430115",
        "agy_flc",
        ["Zara Noor"],
        "sup_azure_creek",
        "Azure Creek Hotel",
        "Dubai",
        "United Arab Emirates",
        "middle_east",
        "Asia/Dubai",
        0,
        2,
        60000,
    )
    # A future stay for the approval rehearsal, independent of Journey B's same-day arrival.
    stay(
        "460000",
        "agy_mrl",
        ["Kai Tan"],
        "sup_harbourlight",
        "Harbourlight Hotel",
        "Singapore",
        "Singapore",
        "southeast_asia",
        "Asia/Singapore",
        10,
        2,
        60000,
    )
    cancelled_at = t0 - timedelta(days=9)
    data.refunds.append(
        Refund(
            id="rfd_77120",
            refund_ref="RF-77120",
            booking_ref="TBOH-415907",
            amount=Money.rupees(42750),
            destination="agency_wallet",
            status="pending_supplier",
            expected_by=cancelled_at + timedelta(days=7),
            history=[
                RefundEvent(status="initiated", at=cancelled_at, note="Hotel cancellation confirmed"),
                RefundEvent(status="pending_supplier", at=cancelled_at, note="Waiting for supplier release"),
            ],
            source=SourceRef(kind="booking_system", ref="RF-77120", label="Refund record", as_of=t0),
        )
    )
    flight_date = data.bookings[0].items[0].check_in
    assert flight_date is not None
    data.flights.append(
        FlightRecord(
            airports=["BOM", "DXB"],
            carrier="SI",
            number="421",
            date=flight_date,
            status="cancelled",
            reason="airspace restriction",
            rebooking_options=[f"SI 421 on {flight_date + timedelta(days=1)}"],
            updated_at=t0,
            source=SourceRef(kind="flight_status", ref="SI421", label="SkyIndus flight status", as_of=t0),
        )
    )
    data.advisories.append(
        AdvisoryRecord(
            kind="airspace_closure",
            id="adv_dxb_airspace",
            region="middle_east",
            airports=["DXB", "DWC"],
            severity="critical",
            title="Dubai airspace closure",
            summary="Flight restrictions affect DXB and DWC.",
            valid_from=t0 - timedelta(days=1),
            valid_to=t0 + timedelta(days=4),
            issuer="Demo airspace authority",
            source=SourceRef(kind="official_advisory", ref="adv_dxb_airspace", label="Airspace advisory", as_of=t0),
        )
    )
    return data
