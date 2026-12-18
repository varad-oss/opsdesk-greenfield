# `/agent/evals/latest` serves the newest eval report

**Type:** additive · **Owner:** M1 · **Contract sections:** 9.3, 15

`GET /api/v1/agent/evals/latest` (staff) now returns the `summary` of the newest report written by
`python -m opsdesk.agent.evals` to `evals/reports/`, instead of fixed numbers. It returns 404 (`not_found`) until a
report exists. The `EvalSummary` shape is unchanged.
