# Travel

Machine 3 owns the synthetic booking system. Consumers import `opsdesk.travel.public`. HTTP readers use `/api/v1/travel`. Run the flagship seed after applying all migrations. No booking or payment is changed by a read.

| Booking | Expected at scenario start |
| --- | --- |
| TBOH-418230 | Three nights at Azure Creek, Dubai. ₹55,200 paid. The current cancellation tier costs ₹18,400. |
| TBOH-415907 | Cancelled stay in Phuket. RF-77120 for ₹42,750 is waiting on the supplier. |
| TBOH-421664 | Singapore arrival in 30 days. |
| TBOH-430115 | Falcon Crest's separate Dubai booking for Journey B. |

## Pricing

The local hotel calendar sets the check-in date. Cutoffs are elapsed hours before its UTC instant, including across daylight saving changes. At exactly 72 hours the one-night tier starts. At exactly 24 hours the full charge starts. Fixed amounts are paise. Fractional paise round up. Charges are capped at the lower of the paid amount and the item price. A non-refundable stay has no free period.

## Integration

- The live read path uses the application role, the current tenant and PostgreSQL row security. In dev and test only, Cases can request the four synthetic bookings before the first travel seed commits. The scoped fallback ends when the SI 421 fixture is present.
- Flight status, advisories and the next-day date-change fixture are registered as agent tools. The five booking, policy, payment and refund handlers are in `BOOKING_TOOLS` pending the M1 type change recorded in the contract note.
- The disruption list reads stored records. Automated detection, alternative hotel inventory, transaction execution and verification are separate backlog items. The booking snapshot has no live operations until the ledger is connected.

Run `make check-travel-domain` from the repository root with the normal PostgreSQL 17 and pgvector development stack.
