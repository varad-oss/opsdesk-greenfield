# Supplier desk and waiver handoff

M3-07, issue #34. The supplier desk uses the paths and DTOs in §§8.7 and 9. The travel branch includes the M2 corrections to both shared tests from `ce0c645`.

## Walkthrough

1. Open OD-10996 as Anita and expand the Dubai overbooking conversation. Azure Creek and Hotel contracting remain the recipients after a ticket transfer. The recipient editor records an audit entry. Email recipients are simulated.
2. For the waiver journey, create an agency ticket for TBOH-418230 and open it as an operations agent. Select **Request waiver**, enter the booking reference and choose **Airspace closure**. On the ticket this opens a new thread with the booked hotel. Inside an existing thread the ticket, booking and participating supplier must match.
3. In manual mode sign in as Azure Creek reservations. Open **Inbox**, choose the waiver, select a decision and enter a note. Only **Record decision** updates the waiver. A regular supplier reply has no effect on pricing.
4. In auto mode the durable worker schedules eligible Azure Creek airspace requests using the configured delay. The synthetic approval carries reference WV-30418. If the supplier already responded or left the thread, a delayed job cannot approve it.
5. For an approved waiver, pass the internal waiver ID from the structured request as `params.waiver_id` to the cancellation quote. Surface the conditions, request new consent and enforce the high-value refund threshold. The original quote remains unchanged.

## Integration

- The staff-only supplier API validates evidence references against the ticket agency. Structured messages include an evidence count. Upload, verification and sharing of file content remain part of M3-12.
- A message emits `supply.side_message.added`. A supplier decision also emits `supply.waiver.decided`. Both share the transaction with the ticket history. Only suppliers with current membership can view messages and answer a waiver.
- Staff communication tools use per-actor replay receipts. Automatic nudges on a thread are limited to one every 24 hours. M1 checks private response classes for four supplier calls. The four shared implementations remain available in `SUPPLIER_TOOLS` until the agent accepts their DTOs. Register them together with the matching agent update. The two independent thread tools are registered now.

### M1-10 and M1-11 compatibility

The updated agent dispatches flight status, advisory and alternative lookups through private response classes. Registering different objects under those names made the agent discard findings or reject proposed dates. All eight travel handlers remain in `travel.tools.BOOKING_TOOLS` for direct use and contract tests. The agent continues to use its bundled adapters until it accepts the shared travel types. The live HTTP routes and the provider used by the ledger remain available.
