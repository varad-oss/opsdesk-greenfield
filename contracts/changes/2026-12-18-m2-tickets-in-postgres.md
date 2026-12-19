# Tickets are stored in Postgres

**Type:** additive · **Owner:** M2 · **Contract sections:** 7, 8.3, 9.1, 16.2

`cases.public`, the ticket endpoints and the `cases.*` tools keep their shapes and now use the database.

**New**

- `theme_id` filter on `GET /tickets` and the ticket exports.
- The `cases.*` events are written to the outbox in the same transaction as the change. The relay delivers them (see 2026-12-19-m2-platform-delivery.md).
- Text or numbers Postgres cannot store (for example a NUL character) give 422 `validation_failed`.
- Staff who create a ticket must name a real agency and one of its users. Assignees must be active staff, and a named
  escalation target must be an escalation manager, ops lead or admin.

**For M3**

- When `travel.public` has both `get_booking` and `get_policy`, tickets use them without a change on our side. Until
  then `cases/bookings.py` uses a stand-in with the facts of sections 16.2 and 16.3. We read `agency_id` and
  `items[].{id, check_in_at, hotel.region, hotel.timezone}` from the booking, and `lcd_at` and `lcd_local` from the
  policy. We call them as the current principal; seeding calls them as `system` with the ticket's agency.
- `cases.seed.seed` reads bookings in a separate transaction, so commit the travel section before the cases section.
  Call it once, after transactions: the earlier "cases (intents)" step in section 16.5 is not needed.
- `sections["cases"]` is validated by `cases.seed.CasesSection`. `archive_rows` is accepted and ignored until M2-14.

**Tests**

- `cases.testing.store` no longer resets the API's tickets. Use the `demo_world` fixture, or `FakeCases()` without a
  database. `tests/cases/test_fake.py` keeps the fake and the real module alike.
- `OPSDESK_TEST_DB_SUFFIX` gives a test run its own database, so parts of the suite can run side by side.

**Differs from section 7:** ticket numbers come from a sequence instead of the `ticket_counter` table, so numbers can
have gaps. The 18 intents stay in code (`cases/intents.py`) instead of an `intent` table. `cases.done_once` holds the
answers of idempotent writes, in the same transaction as the change.
