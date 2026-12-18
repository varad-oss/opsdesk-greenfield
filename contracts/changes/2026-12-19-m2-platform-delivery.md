# Event delivery, live stream, jobs, audit and idempotent retries

**Type:** additive · **Owner:** M2 · **Contract sections:** 8.11, 9, 10.1, 12

These parts of the platform were stubs and now work. Names and shapes are unchanged.

**Events (M1, M3)**

- The relay calls subscribers shortly after the commit, no longer inside the publisher's request. An event can arrive
  twice: dedupe on `event.id`.
- A handler has 10 s. Put longer work in a job. A handler that fails is retried alone, 8 times in all, over about
  10 minutes; then the event is marked failed and logged.
- Events with the same subject arrive in order, except that a retry does not hold up later events.
- In tests nothing is delivered by itself. Call `await core.events.relay_once()` after the commit.

**`GET /events/stream`**

- Messages are named by event type and carry the `EventEnvelope`. Reconnecting with `Last-Event-ID` sends what was missed.
- Staff receive every event. Agencies receive, for their own agency only: `cases.ticket.*`, public `cases.message.added`,
  `transactions.operation.*`, `transactions.consent.*`, `travel.refund.*` and `documents.document.*`. Ask for a type to
  be added in `platform/stream.py`.
- **M3:** suppliers receive nothing, because an event does not say which supplier it concerns. If the supplier portal
  needs live updates, propose a field in a contract issue.
- `useSse` now also reconnects when the server closes a stream normally. `/assist/sessions/{id}/stream` is affected:
  it already resumes by `Last-Event-ID`.

**Jobs**

- `enqueue_job` saves the job in its own transaction, and it can start at once. Call it after your commit or from an
  event handler. A job runs as `system`, inside the agency in `payload["agency_id"]` if there is one.
- A job can run twice after a crash, so it must be safe to repeat. A kind without a handler stays queued.
- In tests call `await core.jobs.run_next_job()`.

**`Idempotency-Key`**

- Works on every POST, PUT, PATCH and DELETE of a signed-in user. The answer is kept for 24 h per user, route and key;
  a replay carries `Idempotency-Replayed: true`. The same key with another body is 409 `idempotency_key_reused`.
- Only successful answers are kept, so a refused request can be corrected and sent again with the same key.
- If the process dies between your commit and storing the answer, a retry runs your endpoint again. **M3:**
  `/transactions/operations/{id}/execute` must therefore keep its own guard inside its transaction.

**Audit**

- `platform.audit_event` is append-only for the app, and only staff can read it. `audit()` uses its own transaction.
- In tests use `platform.testing.audit_log(entity_type, entity_id)` and `clear_audit_log()`.

**Limits:** live streams reach browsers connected to the process that relays the event, so run one API process
(section 1 already assumes this). Delivered events are not deleted yet.
