# M2 stub routes, tools and events

**Type:** additive · **Owner:** M2 · **Contract sections:** 5.3, 6, 8.3, 9.1, 10.2, 11.2, 12, 13

Every M2 endpoint, tool and event in the contract now exists with its final shape. The contract left these
points open. Object in a `type:contract` issue if one does not work for you.

**For M1**

- The assistant may escalate, route, change status and write internal notes on its own agency's tickets
  (`acting_as="ai_agent"`). The agency user may not. Section 5.3 has no row for this, and hand-off needs it.
- The assistant still reads only what the agency may read, so it cannot read internal notes back.
- `cases.create_ticket` takes the agency and requester from the signed-in user. A staff copilot must pass both.
- Every write tool acts once per user, ticket and `ToolContext.idempotency_key`.

**For M1 and M3**

- `core.tools.guarded(roles, action)` builds a tool handler: it runs as `ctx.principal`, checks the role and turns
  a `ProblemError` into `ToolResult.error`. Using it is optional.
- `APIRouter(tags=[...], responses=PROBLEM_RESPONSES)` documents the error body in OpenAPI.
- Tests: `core.testing.as_user("anita")` gives headers, `tool_context(principal, key)` gives a `ToolContext`, and
  `cases.testing.store.cache_clear()` resets the ticket store.
- Agencies see four timeline types, always without `data`: `ticket.created`, `ticket.status_changed`,
  `message.public` and `operation.state_changed`. Put nothing internal in the `summary` of the last one.
- Timestamps must be ISO-8601 with an offset. Numbers are refused. An unreadable body is 422, not 400.

**Behaviour**

- The server sets `requester_id` (agency users) and `created_via`, whatever the request says.
- `POST /tickets/{id}/status` refuses changes that have their own action: escalating, leaving `escalated`, and
  reopening. Resolving an escalation resolves the ticket; returning it reopens the ticket, unassigned.
- Admins may work the escalation queue (section 5.3 allows it; the table in 9.1 leaves them out).
- `at_risk` also lists breached tickets. Views leave out finished tickets, except `linked`.
- First-response targets are ours, since section 13 gives only resolution targets: p1 30 min, p2 2 h, p3 and p4 4 h.

**Still placeholders:** data is in memory and is lost on restart (M2-04, M2-05); no events are published; jobs are
accepted but not run; `/events/stream` sends only keep-alives; routing uses one fixed agent per region (M2-10);
intent suggestions are keyword matches with fixed confidences (M2-09); assignee, requester and agency ids are not
checked against real accounts (M2-04).
