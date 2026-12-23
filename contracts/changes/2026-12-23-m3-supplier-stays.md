# A hotel sees the stays booked at its property

**Type:** additive · **Owner:** M3 (made by M2 with the owner's approval) · **Contract sections:** 10, 11

- `GET /supplier-portal/stays` (supplier) → `list[SupplierStay]`: `booking_ref`, `item_id`, `status`, `hotel`,
  `city`, `room_type`, `board`, `check_in`, `check_out`, `nights`, `lead_guest`, `guests`. Every agency's stays at the
  hotel's own property, earliest check-in first. No price, payment, agency or agency notes.
- Migration `travel_0005`: read-only row-level security for suppliers on `travel.booking_item` (their own items),
  and on `travel.booking` and `travel.traveller` (bookings holding one of their items). Payments, refunds and
  cancellation terms stay agency-only. Agency and staff policies are unchanged.
- The supplier portal gets a "Stays" screen.
