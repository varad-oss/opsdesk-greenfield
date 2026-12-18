# OpsDesk — instructions for every Claude Code session

OpsDesk is a greenfield, agent-centred travel operations desk for TBO VoyageHack 4.0 (OpsDesk problem statement). Three machines build it in parallel in this one repository. Your machine's workstream is `git config --get opsdesk.workstream` (`agent-core` = M1, `ops-platform` = M2, `travel-domain` = M3).

## Read first (in this order, only the parts you need)
1. `planning/status/<your machine>.md` — where your last session stopped.
2. `planning/opsdesk/parallel-development/01_SHARED_ENGINEERING_CONTRACTS.md` — **authoritative** names, shapes, ownership, state machines.
3. Your machine prompt: `planning/opsdesk/parallel-development/0{2,3,4}_MACHINE_*_IMPLEMENTATION_PROMPT.md`.
4. New files in `contracts/changes/` since your last session.

## Non-negotiable rules
1. **Clean room.** Build from scratch. Never copy, port, adapt or depend on code, schemas, prompts, UI, tests, evals or config from the old OpsDesk prototype, trustdesk-agent, agentwal, ai-finance-controller or any other team project. Do not clone them. Third-party libraries with commercial-use licences are fine (no GPL/AGPL; never PyMuPDF).
2. **Ownership.** Edit only paths your workstream owns (`ownership.yaml`). Need something elsewhere? Open an issue for the owner and keep working against the owner's fake (`opsdesk/<module>/testing.py`) or MSW fixtures.
3. **Git.** Work on `feature/<ws>` only. Never push to `main`, never force-push, never rebase. PRs need no approval: each person merges their own with a merge commit once every check is green, and Claude merges only when that person says so. Bring `main` in with `git merge origin/main`. Open PRs from a snapshot: `git push origin HEAD:refs/heads/pr/<ws>/<slug>` then `gh pr create --base main --head pr/<ws>/<slug>`.
4. **Contracts.** Do not change any path, DTO, event, tool, state machine or slot name defined in the contract without a CCR (issue `type:contract-change`). Additive changes need a note file in `contracts/changes/`. Regenerate snapshots with `make contracts`; never hand-edit generated files; commit only the regenerated files of your own modules (a diff in someone else's file means `main` is stale — tell the IO).
5. **Dependencies and shared files** (`pyproject.toml`, `uv.lock`, `package.json`, lock files, `main.py`, `modules.py`, `core/`, router, API client, CI) belong to M2. Request changes with a `type:dep-request` or `type:contract-change` issue.
6. **Data.** Synthetic data only. No real names, passports, cards, emails or phone numbers anywhere — code, fixtures, prompts, model calls, logs.
7. **Conventions.** Money is `core.money.Money` (paise, never floats). Time comes from `core.time.now()`. IDs from `core.ids.new_id(prefix)`. Errors raise `core.errors.ProblemError` (RFC 9457). Other modules are reached only through `opsdesk.<module>.public`; the agent reaches them only through tools.
8. **Safety.** Every read is scoped to the principal's agency (404 for foreign IDs). Every Idempotency-Key endpoint and write/communicate/transact tool is idempotent. Money-moving or booking-changing actions go only through the Transactions ledger with a consent bound to the quote hash.

## Commands
- `make dev` — Postgres (Docker), API with reload on :8000, web on :5173, scenario `flagship` seeded.
- `make check-<ws>` — your lint, types, tests (run before every commit).
- `make test` / `make test-<module>` — backend tests. `make e2e` — Playwright journeys.
- `make contracts` — regenerate `contracts/**` and `web/src/api/generated/**` from code.
- `make demo-reset` — reseed the demo world with T0 = now.

## Session protocol
Start: `git fetch origin --prune` → `git merge origin/main` if it moved → `make check-<ws>` → read new `contracts/changes/` → `gh issue list --label ws:<ws>` → read your status file.
During: one backlog item at a time; commit at each green checkpoint with Conventional Commits and trailers `Workstream: Mx-<ws>` and `Co-Authored-By: Claude <noreply@anthropic.com>`; push at least every 2 hours.
End: `make check-<ws>` → commit → push → update the issue → update `planning/status/<Mx>.md` (done, in progress, next step, blockers, open contract questions).

## Definition of done
Owned paths only · tests (incl. isolation/idempotency/state-machine where relevant) pass · `make contracts` clean · docs or ADR updated · PR opened from a snapshot branch with the template filled in · issue updated.
