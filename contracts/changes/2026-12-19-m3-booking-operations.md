# M3 booking operations and integration

The ledger implements §§8.6, 9, 10 and 13. The HTTP client can use the generated transactions module. The staff and agency APIs share the same guarded service.

## Hotel provider

- The synthetic hotel provider supports cancellation of a confirmed single-item stay, cancellation of its sole selected item and a same-rate move to the next day at Azure Creek. Use `params.check_in` with the new ISO calendar date. A different operation or unsupported parameter fails before any booking change.
- To apply an approved full waiver, include `params.waiver_id` on the cancellation quote. The supplier decision must match the agency, supplier, booking and item. Execution reads it again under a lock. The quote includes the supplier conditions. The supplier decision UI and request workflow belong to a later milestone.
- The booking worker consumes committed `transactions.operation.state_changed` events. A submission has no confirmation number. Confirmation produces a `CNX-` or `AMD-` receipt and a positive refund starts at `initiated`. Verification independently reads back the hotel and any expected refund. A verified cancellation does not imply the refund has settled.
- Reuse the execution key on a temporary failure. Read the current operation using GET after a replay, since HTTP idempotency can return the original submission response. A different key cannot run the same operation a second time.

## M1 coordinator

`transactions.tools.ledger_tools(resolve)` builds the five contract handlers. Consent and execution are hidden from the model. The tests use a simulated resolver. Registration is pending these changes in the agent.

1. Accept the shared `Quote` and `Operation` DTOs. The current agent checks for private stand-in classes. Keep the server-issued quote hash through consent and execution, including on a requote. The stand-in hash omits the quote ID.
2. Expose a lookup in `agent.public` that authenticates the consent request, user decision, message evidence and selected conditions against the current session, operation and quote. The M3 adapter can then return a `ConsentInput`. A request ID by itself is insufficient.
3. Handle pending approval and the asynchronous interval between submission and confirmation. Verify after confirmation. Never tell a traveller that a submitted request has completed.

## M2 integration tests

In the first [branch run](https://github.com/varad-oss/opsdesk-greenfield/actions/runs/50464494516), the test for isolated OpenAPI exports assumed travel had no paths. It can check that each path starts with `/api/v1/travel/` instead. In the two-user ticket idempotency test, use `booking_ref=None` for Arjun because the default booking belongs to a different agency. Assert that both creates return HTTP 201 before comparing IDs. The M3 integration test covers the rejected foreign reference and the two valid requests separately.
