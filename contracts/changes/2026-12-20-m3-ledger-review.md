# Booking operation review · #76

The public DTOs and tool schemas are unchanged. The real travel handlers remain registered because M1 added adapters in `c1ba20a`. The older temporary workaround would remove the integration covered by the M1 cutover tests.

## What to expect

- Multiple quotes may be compared. One active operation can hold the booking at a time. An open or requote that would compete with another live operation returns `409 conflict`. A booking snapshot now shows its open operation, charge and external reference. Submitted and confirmed changes remain visible past the quote deadline until verified.
- A failed attempt that the provider never accepted may be withdrawn or repriced. Repricing moves it through expiry and back to awaiting consent. It preserves the original attempt for review, invalidates prior consent and approval, and requires a new execution key. Retrying a temporary failure against the original valid quote still requires the same key. A discrepancy after submission must be reconciled before another change.
- A human manager or lead may approve only when they neither opened the operation nor recorded consent. This also checks the person represented by an agent. A refused approval leaves the request pending for another reviewer.
- The admin reset and the flagship CLI used by `make demo-reset` remove quotes, operations, attempts, consents, approval requests, refunds and supplier records tied to the named scenario bookings or threads before loading their initial state. The original historic refund is restored. Late confirmation jobs cannot repeat a discarded operation. Ordinary in-process fixture loading keeps its non-reset behavior. The reset preserves archived tickets, unrelated records and the platform audit trail.

## Checks

The ledger suite exercises simultaneous opens on different quotes, expired operations competing with replacements, retry and withdrawal after failure, failed verification, approval separation, and a verified cancellation followed by an admin reset. The agent suite also exercises real booking tools, restart recovery and bulk planning.
