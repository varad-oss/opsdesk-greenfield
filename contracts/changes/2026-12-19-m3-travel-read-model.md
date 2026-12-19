# Flagship bookings, travel reads and event schemas

Additive change from M3 under sections 7, 8.5, 9.4, 10.2, 11.2, 15 and 16.

Nine travel GET operations and the admin demo reset are available. The optional `destination` filter checks hotel cities and flight destinations. The agency booking pages and ticket booking card consume the generated types. The events for the four emitting M3 modules have payload schemas. This change does not publish transactions or alter bookings.

## Agent integration

M1 currently checks tool outputs with `isinstance` against its private stand-ins. Publishing the overlapping tools individually would make valid lookups fail or drop findings. M3 tests all eight handlers directly. The registered tools now cover flight status, advisories and alternative stays.

Before enabling `travel.tools.BOOKING_TOOLS`, adapt M1's resolve, investigate and execution recheck nodes to consume these fields.

| Stand-in usage | Contract data |
| --- | --- |
| `ref`, `hotel`, `city`, string travellers | `booking_ref`, `items[].hotel.name`, `items[].hotel.city`, `travellers[].full_name` |
| `current_tier`, `lcd` | `tiers[current_tier_index]`, `lcd_at` and `lcd_local`. Monetary quotes belong to Transactions. |
| `RefundSnapshot.ref`, `age_days` | `refund_ref` and the first `history[].at` |
| Payment and search wrappers | `payments[]` and `bookings[]` with section 8.5 DTOs |

The registry accepts tools named after a module in the fixed module list. The contract's `research.web_search` requires a registry decision from M1 and M2 before registration.

## Ticket integration

Travel lookups return 404 for foreign references. Cases converts a missing or foreign booking during ticket creation into a field error. In `tests/cases/test_tickets_api.py`, `test_the_same_key_from_two_users_is_two_requests` uses Monsoon Trails' `TBOH-415907` for the second user from Banyan Route. M2 can pass `booking_ref=None` on that second create to isolate the idempotency assertion. The M3 integration regression covers both rejection of the foreign reference and separate tickets with the same key.
