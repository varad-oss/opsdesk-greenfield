# Ticket changes notify people

**Type:** additive · **Owner:** M2 · **Contract sections:** 8.11, 9.1, 10.2, 12

- New event `platform.notification.created` `{ notification_id, user_id }`. On the live stream only that person gets it.
- `platform.public.notify` takes an optional `event_id`. Pass it from an event handler: an event delivered twice then
  tells each person once. Existing calls work as before, and now also show up live.
- Types sent by `cases`: `ticket.assigned`, `ticket.escalated`, `ticket.reply`, `ticket.resolved`, `ticket.at_risk`,
  `ticket.breached`, `ticket.supplier_reply`. `data` holds `ticket_id`.
- The header lists them for agencies and staff. Suppliers get none yet.
- Web: components that call `useSse` with the same path share one connection.
