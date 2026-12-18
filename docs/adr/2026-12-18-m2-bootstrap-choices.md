# Bootstrap choices that differ from, or add to, the plan

**Date:** 2026-12-18 · **Owner:** M2

| Choice | Why |
|---|---|
| TypeScript 5.9 and ESLint, although the Vite template now ships TypeScript 7 and oxlint | `openapi-typescript` needs TypeScript 5 and `typescript-eslint` does not support 7. npm refused a second, nested version. |
| `/api/v1/health` returns 503 with `status: "degraded"` when Postgres is down | Load balancers and the CI wait loop should not see a broken app as healthy. |
| Backend tests use their own database, `opsdesk_test`, rebuilt on every run | Tests never touch seeded development data. |
| Events reach subscribers in process after commit | Stand-in until the outbox relay (M2-05). Events are already stored in `platform.outbox_event`. |
| `IdempotencyMiddleware` and `run_job_loop` do nothing yet | Stubs, as planned for I0. Replay protection and jobs arrive with M2-05. |
| A row count of zero, not an error, when no tenant is set | Row-level security fails closed: forgetting the tenant hides agency rows instead of leaking them. |

The bootstrap landed on 18 December, two days after the planned D0. Milestone dates in the plan are unchanged.
