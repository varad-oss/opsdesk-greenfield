# At-risk and breached events are published

**Type:** additive · **Owner:** M2 · **Contract sections:** 6, 8.11, 10.2, 13

Names and shapes are unchanged.

- `sla.ticket.at_risk` and `sla.ticket.breached` are now published: by a job every 60 s, and right after any
  `cases.ticket.*` event. Each state is announced once per due time; a new due time is announced again.
- `JobSpec` takes `every_s`: such a job runs by itself at that interval, in every API process, so it must be
  idempotent. It needs no `enqueue_job()`.
- New in `cases.public`: `at_risk()` and `agencies_with_open_tickets()`.
- `sla.sla_clock` keeps only what was announced. The state is still worked out from the ticket on every read.
- Not built: the `sla_policy` table of section 6. The policies are code (`sla/public.py`), nothing edits them yet.
