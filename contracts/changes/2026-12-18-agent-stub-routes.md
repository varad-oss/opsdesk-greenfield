# M1 agent stub routes, stream, tools, events and tables

**Type:** additive · **Owner:** M1 · **Contract sections:** 7, 8.10, 8.11, 9.3, 10.2, 10.3, 11.2, 12, 13

Every M1 endpoint, stream event, tool, event and table in the contract now exists with its final shape.
Snapshots: `contracts/{openapi,events,tools}/agent.json`, `web/src/api/generated/agent.ts` and `agent-stream.ts`.

**For M2**

- Slot data: `GET /agent/tickets/{ticket_id}/brief` (staff) returns a `HandoffBrief` or 404. `opsdesk.agent.public.get_brief(ticket_id)` is the in-process version.
  In tests, arrange a brief with `opsdesk.agent.testing.store().add_brief(brief)` and reset with `store.cache_clear()`.
- `GET /agent/evals/latest` (staff) returns a fixed `EvalSummary` until the eval runner lands (M1-18).
- The agent's error responses are documented with a local copy of `PROBLEM_RESPONSES`, plus 400 for an unreadable body,
  which core still returns on `main`. Both go when PR #64 merges.

**For M3**

- `AssistSessionView.operations` and the `operation.updated` stream event carry `LedgerOperation`/`LedgerQuote`, and
  `documents` carries `AssistDocument`. They are field-for-field copies of `transactions.Operation`, `Quote` and
  `documents.Document` (§8.6, §8.9), named differently so the OpenAPI schema names cannot collide with yours. Once your
  `public.py` exports those models, the agent switches to them; tell M1 if a field differs.

**Behaviour of the stubs (until the orchestrator, M1-05)**

- The first message in a session replays the canned flagship run F1 (§16.2), whatever the text: three issues; the
  requested cancellation first at ₹18,400; one pending consent; a hand-off brief for the refund issue; the run waits for
  consent. Later messages get a short acknowledgement.
- Consent checks ownership, then the exact `quote_hash` (`consent_mismatch`); a different decision on a decided request is
  `invalid_transition`; repeating the same decision is idempotent. Approve → operation `consented`, decline → `withdrawn`.
  Nothing executes yet.
- The SSE streams send `retry: 3000`, number every event with `id:` and resume after `Last-Event-ID`. A stub stream ends
  after the stored events; the client reconnects and receives only new ones.
- `GET /agent/runs/{run_id}` for the owning agency user leaves out `llm` steps and zeroes cost and token counts.
- Data is in process memory and lost on restart. The `agent` tables (with RLS) and `agent_ckpt` checkpointer tables are
  migrated and used from M1-05.
