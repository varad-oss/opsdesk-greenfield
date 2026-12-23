"""Travel API and tool value objects (contract §8.5)."""

from datetime import date as Day
from typing import Literal

from pydantic import BaseModel, Field

from opsdesk.core.money import Money
from opsdesk.core.tenancy import Region
from opsdesk.core.time import UtcDatetime
from opsdesk.core.types import SourceRef


class Traveller(BaseModel):
    id: str
    full_name: str
    type: Literal["adult", "child"]
    nationality: str | None = None
    document_ref_masked: str | None = None


class Hotel(BaseModel):
    name: str
    city: str
    country: str
    region: Region
    timezone: str
    room_type: str
    board: str
    nights: int = Field(gt=0)


class Flight(BaseModel):
    carrier: str
    number: str
    origin: str
    destination: str
    departure_at: UtcDatetime
    pnr: str


class BookingItem(BaseModel):
    id: str
    type: Literal["hotel", "flight", "transfer"]
    supplier_id: str
    status: str
    hotel: Hotel | None = None
    check_in: Day | None = None
    check_out: Day | None = None
    check_in_at: UtcDatetime | None = None
    flight: Flight | None = None
    price: Money
    refundable: bool


class SupplierStay(BaseModel):
    """A stay at the hotel's own property, as the hotel needs it: who arrives, when, in what room.
    No price, payment or agency: those are between the agency and TBO."""

    booking_ref: str
    item_id: str
    status: str = Field(description="The booked item's status, e.g. confirmed or cancelled.")
    hotel: str
    city: str
    room_type: str
    board: str
    check_in: Day
    check_out: Day
    nights: int
    lead_guest: str
    guests: list[str]


class Booking(BaseModel):
    id: str
    booking_ref: str
    agency_id: str
    status: Literal["confirmed", "cancelled", "partially_cancelled", "completed"]
    lead_traveller: str
    travellers: list[Traveller]
    items: list[BookingItem]
    total: Money
    paid: Money
    created_at: UtcDatetime
    agency_notes: str | None = None


class PolicyTier(BaseModel):
    from_hours_before_check_in: int = Field(ge=0)
    to_hours_before_check_in: int | None = Field(default=None, ge=0)
    charge_type: Literal["none", "nights", "percent", "fixed"]
    value: int = Field(ge=0)
    label: str


class PolicyTerms(BaseModel):
    id: str
    booking_item_id: str
    version: str
    timezone: str
    tiers: list[PolicyTier] = Field(min_length=1)


class CancellationPolicy(PolicyTerms):
    lcd_at: UtcDatetime
    lcd_local: str
    current_tier_index: int
    source: SourceRef


class OperationSummary(BaseModel):
    id: str
    type: str
    state: str
    charge: Money
    external_ref: str | None = None


class BookingSnapshot(Booking):
    policy: CancellationPolicy | None = None
    open_operations: list[OperationSummary] = Field(default_factory=list)


class Payment(BaseModel):
    id: str
    booking_ref: str
    amount: Money
    method: Literal["wallet", "card", "bank_transfer", "credit_line"]
    status: str
    at: UtcDatetime


RefundStatus = Literal["initiated", "pending_supplier", "processing", "completed", "failed"]


class RefundEvent(BaseModel):
    status: RefundStatus
    at: UtcDatetime
    note: str


class Refund(BaseModel):
    id: str
    refund_ref: str
    booking_ref: str
    operation_id: str | None = None
    amount: Money
    destination: Literal["agency_wallet", "credit_line", "original_method", "credit_note"]
    status: RefundStatus
    expected_by: UtcDatetime | None = None
    history: list[RefundEvent]
    source: SourceRef


class FlightStatus(BaseModel):
    carrier: str
    number: str
    date: Day
    status: Literal["scheduled", "delayed", "cancelled", "diverted", "departed", "arrived"]
    reason: str | None = None
    rebooking_options: list[str]
    updated_at: UtcDatetime
    source: SourceRef


class Advisory(BaseModel):
    id: str
    region: Region
    airports: list[str]
    severity: Literal["info", "warning", "critical"]
    title: str
    summary: str
    valid_from: UtcDatetime
    valid_to: UtcDatetime
    issuer: str
    source: SourceRef


class Disruption(BaseModel):
    id: str
    kind: Literal["flight_cancellations", "airspace_closure", "weather", "strike"]
    airports: list[str]
    window_from: UtcDatetime
    window_to: UtcDatetime
    affected_booking_refs: list[str]
    detected_at: UtcDatetime
    source_refs: list[SourceRef]


class Alternative(BaseModel):
    kind: Literal["date_change", "alternative_hotel"]
    booking_ref: str
    description: str
    price_difference: Money
    available: bool
    valid_until: UtcDatetime
    source: SourceRef


class FlightRecord(FlightStatus):
    """Internal feed metadata. The public FlightStatus contract stays unchanged."""

    airports: list[str] = Field(default_factory=list)


class AdvisoryRecord(Advisory):
    kind: Literal["airspace_closure", "weather", "strike"] = "airspace_closure"


class TravelSection(BaseModel):
    bookings: list[Booking]
    policies: list[PolicyTerms]
    payments: list[Payment]
    refunds: list[Refund]
    flights: list[FlightRecord]
    advisories: list[AdvisoryRecord]
