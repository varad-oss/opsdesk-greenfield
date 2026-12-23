# The assistant handles name corrections, room changes and agency credits

**Type:** additive · **Owner:** M1 (made by M2 with the owner's approval) · **Contract sections:** agent options, consent

- `ResolutionOption.kind` gains `amend_name` and `amend_room`. Credits use the existing `credit`. The contract
  check calls a new response enum value breaking; the integration owner approved it on 23 Dec (the only client,
  the web app, is regenerated and labels both).
- A complete `name_correction`, `change_room` or `issue_credit` request is now quoted through
  `transactions.quote_operation`, shown on a consent card and, once approved, executed and read back, one per
  run like cancellations and date changes. Quote parameters:
  - `name_correction`: `traveller` (as booked) and `new_name`. Only a spelling fix is offered (similarity of at
    least 0.75); anything further goes to a person.
  - `change_room`: `room_type`.
  - `issue_credit`: `amount_minor` and `reason`. The credit is the quote's `breakdown.refund`.
- When the corrected spelling is missing, the assistant asks for it once, as it already did for a room type.
- The eval stand-in ledger applies the approval threshold to credits at consent. The ledger applies it to every
  operation; the stand-in keeps its scripted waiver loop unchanged.
- The eval runner lets ticket creation see the scenario's bookings (`cases.extra_booking_source`), so hand-offs
  on scenario bookings open their tickets.
