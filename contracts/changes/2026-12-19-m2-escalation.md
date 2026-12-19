# Escalating hands the ticket over

**Type:** additive · **Owner:** M2 · **Contract sections:** 8.3, 9.1, 10.2, 12

Names and shapes are unchanged.

- Escalating sets the ticket's `assignee_id` to `to_user_id`, or to nobody when none is named. It used to keep the
  agent who escalated. `cases.public.escalate`, the `cases.escalate_ticket` tool and `FakeCases` do the same.
- Accepting an escalation publishes `cases.ticket.updated` with `changed: ["assignee_id", "escalation"]`.
- New screen `/ops/escalations` for escalation managers, leads and admins.
- The browser tests take `E2E_API_PORT` and `E2E_WEB_PORT`, for when the usual ports are taken.
