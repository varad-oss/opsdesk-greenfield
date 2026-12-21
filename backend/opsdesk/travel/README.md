# Travel

Machine 3 owns the synthetic booking system. Consumers import `opsdesk.travel.public`. HTTP readers use `/api/v1/travel`. Run the flagship seed after applying all migrations. No booking or payment is changed by a read.

| Booking | Expected at scenario start |
| --- | --- |
| TBOH-418230 | Three nights at Azure Creek, Dubai. ₹55,200 paid. The current cancellation tier costs ₹18,400. |
| TBOH-415907 | Cancelled stay in Phuket. RF-77120 for ₹42,750 is waiting on the supplier. |
| TBOH-421664 | Singapore arrival in 30 days. |
| TBOH-430115 | Falcon Crest's separate Dubai booking for Journey B. |
| TBOH-460000 | Merlion Path's INR 60,000 approval example for Esha. |

## Pricing

The local hotel calendar sets the check-in date. Cutoffs are elapsed hours before its UTC instant, including across daylight saving changes. At exactly 72 hours the one-night tier starts. At exactly 24 hours the full charge starts. Fixed amounts are paise. Fractional paise round up. Charges are capped at the lower of the paid amount and the item price. A non-refundable stay has no free period.

## Integration

The travel reads use the application role, the current tenant and PostgreSQL row security. All eight read tools are registered. The dev and test fallback for isolated ticket fixtures stops when SI 421 is present. Quotes always use the locked provider booking. The ledger tracks outstanding operations and verifies changes through a separate read.

## Live adapter readiness

Only synthetic hotel and flight providers run today. Keep the existing `opsdesk.travel.public` boundary and normalized types when adding a provider. The notes below describe proposed mappings. No live credentials, booking calls or provider certification are included.

### Hotel terms and money

Use the [TBO Holidays Hotel API 7.0 cancellation policy response, page 34](https://api.tbotechnology.in/pdf/TBOHolidays_HotelAPI_v7.pdf#page=34) as a versioned mapping reference. Confirm the contracted version, time zone and currency with the provider before onboarding.

| Provider data | OpsDesk field and validation |
| --- | --- |
| Booking and room identifiers | Resolve the provider reference and room index within the authenticated agency. Keep a stable internal `booking_ref` and `booking_item_id`. An ambiguous room requires review. |
| `CancelPolicies/CancelPolicy`, `FromDate`, `ToDate` | Interpret each boundary in the contracted hotel time zone. Convert to UTC, then to elapsed hours before `check_in_at`. Require contiguous, unambiguous windows representable by `PolicyTier`. Preserve a policy version for repricing. |
| `LastCancellationDeadline` | Compare with the free tier's end. Expose the agreed instant as `lcd_at` and the local time with offset as `lcd_local`. A deadline before purchase cannot grant a new free period. Reject a conflicting or ambiguous boundary. |
| `ChargeType` and `CancellationCharge` | Convert INR fixed amounts with decimal arithmetic to integer paise. Map Percentage to integer percent and Night to whole nights. Only use the current nights formula for an equal nightly rate. Unsupported currency, fractional tiers or varying rates require review. |
| `TextPolicy` or missing structured terms | Preserve the text for staff. Block automatic quotes until the provider supplies authoritative terms. |

For example, a three-night INR 55,200 stay at equal rates has a one-night charge of 1,840,000 paise. With an approved full waiver the new quote has zero charge and a 5,520,000-paise refund. The changed quote requires fresh consent and independent approval at the default threshold.

### Provider interfaces

| Existing async boundary | Live implementation requirements |
| --- | --- |
| `get_booking(booking_ref) -> BookingSnapshot`, `get_policy(booking_ref, item_id) -> CancellationPolicy` | Check agency ownership before fetching, validate the returned item and currency, and retain provider version and observation time. |
| `locked_snapshot(session, ref)`, `reserve_change(session, ref, operation_id)` | Serialize competing changes locally. Recheck price, consent hash, approval and supplier terms before submission. |
| `confirm_change(session, ref, item_id, operation_id, refund, new_date) -> (receipt, refund_ref)` | Use a durable request keyed by operation ID. Keep external network I/O outside the database lock. After an uncertain timeout, reconcile the provider request before retrying. Keep pending actions submitted until confirmation. |
| `check_receipt(session, ref, operation_id, receipt, item_id, refund_ref, amount, new_date) -> bool` | Independently refetch booking and refund, compare item, resulting state, amount and reference. A mismatch requires reconciliation. An initiated refund is still outstanding. |
| `get_flight_status(carrier, number, date) -> FlightStatus` | Match a unique departing flight, preserve provenance and provider update time, and distinguish missing information from cancellation. |

For a commercial flight feed, [Cirium FlightStats Flight Status by Flight](https://developer.flightstats.com/api-docs/flightstatus/v2/flight) returns a list of flight records. Query by carrier, flight number and departure date at origin. Check the airports and operating carrier for codeshares. Map only recognized states, normalize timestamps to UTC and use a `flight_status` source with the provider record ID. Keep an absent reason empty. Treat ambiguous, stale or unavailable status as unconfirmed. Flight evidence alone cannot approve a waiver.

### Feature flags and rollout

- `OPSDESK_SUPPLIER_AUTORESPONDER` defaults to `manual`. The synthetic `auto` path uses `OPSDESK_SUPPLIER_AUTORESPONDER_DELAY_S` (20 seconds by default). Disable the synthetic worker for real suppliers.
- `OPSDESK_APPROVAL_THRESHOLD_INR` defaults to 50,000. The threshold applies to the greater of charge and refund. `OPSDESK_WEB_RESEARCH_ENABLED` defaults to false. [Web research](../knowledge/README.md) cannot establish booking facts.
- There is no live hotel or flight switch today. Proposed independent modes are synthetic, shadow reads and live reads. Enable writes separately only after reconciliation, duplicate submission, isolation, time-zone and policy boundary tests pass. On rollback stop new submissions and reconcile outstanding provider operations before changing the backing data source.

Run `make check-travel-domain` from the repository root with PostgreSQL 17 and pgvector.
