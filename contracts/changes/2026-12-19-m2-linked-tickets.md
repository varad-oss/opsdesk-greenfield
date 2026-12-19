# Linked tickets: probable duplicates

**Type:** additive · **Owner:** M2 · **Contract sections:** 8.3, 9.1, 10

Names and shapes are unchanged.

- `GET /tickets/{id}/linked` and `cases.get_linked_tickets` can now return the reason `duplicate`, with the text
  similarity as `score`. The strongest reason comes first: `duplicate`, `same_booking`, `case_group`,
  `same_agency_intent`.
- Duplicates are found by a job shortly after a ticket is created, so `linked_count` in the answer to a create call
  does not include them yet. `cases.ticket.updated` with `changed: ["linked_count"]` follows when they are found.
- Tickets with the same `case_group_id`, or about two different bookings, are never duplicates of each other.
- `FakeCases` does not look for duplicates.
