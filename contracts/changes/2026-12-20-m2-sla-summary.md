# Leads read deadline counts

**Type:** additive · **Owner:** M2 · **Contract sections:** 8.3, 9.1, 15.1

- `GET /sla/summary` (escalation_manager, ops_lead, admin) → `{open, breached, at_risk, ok, paused, unassigned}`, over
  unfinished tickets. `open` is the sum of the four states. `unassigned` counts the `triage` view.
- `cases.public.open_counts()` returns the same counts for the current principal.
- New screen `/ops/overview` (M2) for the same roles. It also shows `/agent/evals/latest`, and treats a 404 and the
  placeholder run `eval_stub` as "not evaluated yet".
