# 00 — Parallel Development Coordination

**Audience:** the three humans operating Machines 1–3 and their Claude Code sessions.
**Companion files:** `01_SHARED_ENGINEERING_CONTRACTS.md` (what to build against), `05_GITHUB_SETUP_AND_COMMANDS.md` (exact commands), `github/` (CI, templates, scripts to install at bootstrap).

GitHub stores code; it does not coordinate three Claude Code instances. This document is the coordination protocol: who owns what, when work merges, how changes to shared things are announced, and what each session does at its start and end.

---

## 1. Roles

| Role | Who | Responsibilities | Time budget |
|---|---|---|---|
| **M1 — Agent Core** | Developer 1 + Claude Code | `opsdesk/ai`, `opsdesk/agent`, `evals/`, `web/src/features/assist`, `e2e/agent` | 100 % build |
| **M2 — Ops Platform** | Developer 2 + Claude Code | `opsdesk/core`, `iam`, `cases`, `routing`, `sla`, `insights`, `exports`, `platform`, app shell, design system, API client, ops console, CI, infra, scripts | ~75 % build, ~25 % integration (rising to ~50 % on D5–D7) |
| **Integration Owner (IO)** | Developer 2 (M2) | reviews and merges every PR into `main`, protects contracts, runs integration tests, keeps `main` green, owns staging and release readiness, decides contract disputes | included above |
| **Repository owner** | `varad-oss` | creates the repo, invites collaborators, applies branch protection and repo settings (personal-account repos only let the owner change settings) | ~30 min on D0 |
| **M3 — Travel Domain** | Developer 3 + Claude Code | `opsdesk/travel`, `transactions`, `supply`, `knowledge`, `documents`, `seed`, `web/src/features/travel`, `e2e/travel` | 100 % build |

**Recommendation:** Varad (repository owner) operates Machine 2, so the owner and the Integration Owner are the same person. If someone else runs M2, Varad still performs the settings steps in `05` §2 and that person does reviews and merges.

**Why M2 integrates:** M2 owns every single-owner shared file (manifests, entry points, migration environment, CI, app shell, API client). Contract disputes and dependency requests land with the person who can resolve them without waiting. To keep M2 balanced, side conversations, the supplier portal, documents and the knowledge base were placed in M3, and AI services for intents and themes in M1 (see `21_THREE_MACHINE_PARALLEL_DEVELOPMENT_PLAN.md` §3).

---

## 2. Repository initialisation (D0, Tue 16 Dec)

| Step | Who | Time | Result |
|---|---|---|---|
| 1. Create private repo `varad-oss/opsdesk-greenfield`, confirm GitHub Pro (needed for branch protection on a private repo), set merge settings, invite collaborators | repo owner | 09:00–09:30 | empty repo; invitations sent |
| 2. Accept invitations, install tools, authenticate | M1, M3 (and M2) | 09:00–10:00 | `gh auth status` OK on all machines |
| 3. **Bootstrap** — scaffold exactly as in prompt `03` §8.1 and contract §1, in two direct pushes: **B1** (planning pack, templates, backend skeleton, infra, Makefile, scripts) and **B2** (frontend shell with placeholders, e2e smoke); tag `v0.0-bootstrap` after B2 | M2 | B1 09:30–11:00 · B2 11:00–12:00 | runnable skeleton, CI green |
| 4. Apply branch protection, labels, milestones (`scripts/bootstrap_github.sh`) | repo owner | 12:00–12:15 | `main` protected |
| 5. Create workstream branches from the tag and push them | each machine for its own branch | 12:15 | `feature/agent-core`, `feature/ops-platform`, `feature/travel-domain` exist |
| 6. Contract stubs for I0 (contract §18) | each machine | 12:30–19:00 | PR `[M1] I0 …`, `[M2] I0 …`, `[M3] I0 …` |
| 7. Merge I0 PRs in order M2 → M3 → M1, run e2e smoke | IO | 19:00–20:30 | **I0 Skeleton + Contract Freeze v1** |

M1 and M3 may clone right after B1 and start backend stubs on their branches (created from the B1 commit; they merge `main` after B2). Before B1, they do not wait idle: they read the contract, write their module design ADRs (`docs/adr/2026-12-16-m1-agent-graph.md`, `…-m3-transactions-ledger.md`) in a scratch folder, prepare scripted-model fixtures and synthetic document specs, then commit them once their branch exists.

The only direct commits to `main` are the bootstrap commits made before protection is switched on. After step 4 nobody pushes to `main`.

---

## 3. Branches

| Branch | Owner | Lifetime | Rules |
|---|---|---|---|
| `main` | IO | permanent | protected; changes only through PRs with green required checks; always runnable |
| `feature/agent-core` | M1 | whole project | only M1 pushes; no force-push; sync from `main` by merge |
| `feature/ops-platform` | M2 | whole project | only M2 pushes; same rules |
| `feature/travel-domain` | M3 | whole project | only M3 pushes; same rules |
| `pr/<ws>/<slug>` | that workstream | until merged | **PR snapshot**: a frozen pointer to a commit on the workstream branch, created with `git push origin HEAD:refs/heads/pr/<ws>/<slug>`; PRs are opened from it so review never sees a moving target while the machine keeps pushing (`05` §6.4); deleted on merge |
| `fix/<slug>` | IO | hours | urgent fixes to `main` (via PR) |
| `revert/pr-<n>` | IO | hours | reverting a breaking merge (via PR) |

Tags: `v0.0-bootstrap`, `i0`, `i1`, `i2`, `i3`, `v1.0-prototype` (RC1/submission), `stable-YYYYMMDD-HHMM` (IO tags `main` after every green e2e run; recovery points).

**Long-lived branches work because:** merges into `main` use merge commits only (no squash, no rebase), so a workstream branch never has to be rewritten. After each merge the owner brings `main` back into its branch with `git merge origin/main`. Individual commits stay visible, which the PS asks for ("Finalists will be asked individually about the parts they built").

---

## 4. Commits

**Format (Conventional Commits):** `<type>(<module>): <imperative summary ≤ 72 chars>`
Types: `feat`, `fix`, `test`, `refactor`, `docs`, `chore`, `perf`, `contract` (contract-affecting change). Example: `feat(transactions): bind consent to quote hash`.

Body (when useful): what and why, tests run, contract impact. Trailers on every commit:

```
Workstream: M3-travel-domain
Co-Authored-By: Claude <noreply@anthropic.com>
```

**Frequency:** commit at every green checkpoint (a test passes, a stub becomes real, a component renders) — typically every 30–60 minutes of work. **Push at least every 2 hours and always at the end of a session.** Never commit failing tests to your branch's tip at session end; mark unfinished tests `xfail` with an issue number instead.

**Scope:** one concern per commit; never mix formatting churn with logic; never commit generated files without regenerating them from source (`make contracts`).

---

## 5. Pull requests

**When:** at least once per day per workstream, and for every milestone (I0–I3). Small PRs merge faster: aim for < 800 changed lines excluding generated files. A workstream has at most one open PR at a time; open it from a `pr/<ws>/<slug>` snapshot branch and mark it ready at least 30 minutes before a merge window.

**Title:** `[M1|M2|M3] <milestone>: <summary>` — e.g. `[M3] I1: quote engine, consent binding, execute + verify`.

**Body:** the template in `github/PULL_REQUEST_TEMPLATE.md` (installed as `.github/PULL_REQUEST_TEMPLATE.md`): summary, issues closed, files/modules changed, contract impact (none / additive with `contracts/changes/` file / breaking with CCR link), dependencies on other PRs, testing evidence (commands + results), acceptance criteria checklist, screenshots for UI, clean-room declaration, AI-assistance note.

**Review requirements:**

- Every PR is reviewed by the IO. PRs authored by the IO (M2) are reviewed by M1 or M3 (whoever is available first).
- With separate GitHub accounts, branch protection requires 1 approval. With one shared account, GitHub cannot require approval (authors cannot approve their own PRs), so the IO records the review as a PR comment `IO-REVIEW: approved` and branch protection relies on required checks.
- The reviewer checks: contract conformance, ownership (no edits outside the branch's directories unless labelled), tests present for new behaviour, isolation and idempotency tests where required, no secrets, clean-room declaration ticked.

**Merge strategy:** "Create a merge commit" only. Squash and rebase merges are disabled in repo settings. **Auto-merge is disabled.** The IO merges manually after required checks are green and the review is done. No `--admin` merges.

**Merge order when several PRs are ready:** providers before consumers: M2 platform/core → M3 domain → M1 agent → M2 console pages that consume them. Within a day: the PR that unblocks the most others first.

---

## 6. Interface freezing

| Freeze | When | What is frozen | What may still change |
|---|---|---|---|
| Contract v1 (I0) | Tue 16 Dec 20:00 | every path, DTO, event, tool name and schema in contract §8–§16; frontend slot names | additive changes with a `contracts/changes/` note; breaking only by CCR |
| Contract v2 (I2) | Fri 19 Dec 22:00 | everything above as implemented | additive only; breaking only for bug fixes approved by IO |
| Feature freeze (I3) | Sun 21 Dec 22:00 | features | bug fixes, copy, performance, demo polish |
| Release freeze (RC1) | Tue 23 Dec 18:00 | everything | only IO-approved demo blockers |

**CCR flow (breaking change):** owner opens issue `type:contract-change` → names consumers and migration → consumers reply `ack` within 2 working hours (silence → IO decides) → owner implements, keeping the old shape until consumers merge → `contracts/changes/` file → PR labelled `contract-change`.

---

## 7. Working independently: fakes and mocks

No machine waits for another machine's implementation:

| Need | How to work before the provider is ready |
|---|---|
| Backend calls into another module | provider's `opsdesk/<m>/testing.py` fakes (shipped in I0 PRs), selected in tests by fixtures |
| Agent tools of another module | tool stubs from I0 return contract-shaped fixtures; the scripted model drives the graph |
| Frontend data | MSW handlers generated from `contracts/openapi/*.json`; contract fixtures in `web/src/api/fixtures/<module>/` owned by the provider |
| AI calls | `OPSDESK_MODEL_PROVIDER=scripted` with fixtures per purpose |
| Demo world | M3's seed scenario from I0 (static fixtures first, full generator by I1) |

---

## 8. Integration cadence

| Rhythm | What |
|---|---|
| **Daily merge window 13:00–14:00 IST** | IO merges ready PRs, runs e2e on `main`, tags `stable-*` |
| **Daily merge window 21:00–22:00 IST** | same; milestone merges land here |
| **After each merge** | every machine runs the sync procedure (`05` §5.3) at its next session start |
| **Milestones I0–I3** | integration demo on `main`: the IO runs the milestone e2e suite and posts results in the pinned issue `#1 Integration status` |

The **pinned issue `#1 Integration status`** is the single place to see integration health: the IO posts after each merge window — merged PRs, `main` status, failing checks, next merge order, blockers.

---

## 9. Conflict prevention

1. Directory ownership (contract §1) enforced by CODEOWNERS review requests and the `ownership` CI job; cross-ownership edits need the `cross-ownership-approved` label set by the IO.
2. Single owners for manifests, entry points, migration environment, router, API client and CI (contract §2).
3. Generated files are per module (`contracts/openapi/<m>.json`, `web/src/api/generated/<m>.ts`), so two machines never regenerate the same file.
4. Migrations live in per-owner Alembic branches; one linear chain per directory.
5. Feature folders and slots in the frontend; route and slot names frozen.
6. New shared things (ADR, contract notes) are new files with date + machine prefixes, never edits to a shared list.
7. `main` is merged into each branch at least daily so conflicts stay small.
8. Local git hook (`scripts/git-hooks/pre-push`) blocks pushes to `main` and to other machines' branches.
9. Claude Code deny rules (`.claude/settings.json`) block force pushes, pushes to `main`, `gh pr merge` on M1/M3, `git reset --hard` on shared refs, and edits to manifests from non-owners (the hook and CI catch anything the deny rules miss).

**Resolving a merge conflict in your branch:** only resolve hunks in files you own. If the conflict is in a file you do not own, take `main`'s version (`git checkout --theirs <file>` during a merge of `origin/main`), then re-apply your intent through the owner (issue). For generated files, regenerate (`make contracts`) instead of hand-merging.

---

## 10. Cross-workstream failures and recovery

| Situation | Action | Owner | Target time |
|---|---|---|---|
| A PR fails CI | author fixes on their branch | author | same session |
| A PR passes CI but breaks e2e on `main` after merge | IO opens `revert/pr-<n>` PR with `git revert -m 1 <merge-sha>`, merges it after checks, re-tags stable; opens `type:integration` issue with logs to the author | IO | revert within 30 min |
| Consumer and provider disagree on behaviour | the contract decides; whoever deviates fixes; if the contract is silent, the IO decides within 1 h and records a `contracts/changes/` note | IO | 1 h |
| A provider is late and blocks a milestone | consumer keeps using the fake; IO moves the dependent journey to the next milestone and notes it in issue #1 | IO | — |
| `main` broken and the cause is unclear | IO resets deployment to the last `stable-*` tag (staging), bisects with `git bisect` on a worktree, reverts the culprit merge | IO | 1 h |
| Bad data or migration on staging | `make demo-reset` (reseed) or restore the staging DB snapshot taken at each `stable-*` tag | IO | 15 min |

`main` is never force-pushed. Recovery always moves forward with revert commits.

---

## 11. Task tracking (lightweight)

- **GitHub Issues are the source of truth for work status.** One issue per deliverable item from the machine prompts' backlogs (each prompt lists them). M2 creates the initial issues at bootstrap with `scripts/create_issues.sh` (from `06_TASK_BACKLOG.md`), or each machine creates its own on D0.
- **Labels:** `ws:agent-core`, `ws:ops-platform`, `ws:travel-domain`; `type:feature`, `type:bug`, `type:contract-change`, `type:dep-request`, `type:integration`, `type:chore`; `priority:p0`, `priority:p1`, `priority:p2`; `status:blocked`; `contract-change`, `contract-additive`, `cross-ownership-approved`.
- **Milestones:** `I0 Skeleton` (16 Dec), `I1 Thin slice` (17 Dec), `I2 Flagship` (19 Dec), `I3 Feature complete` (21 Dec), `RC1 Prototype` (23 Dec), `Finale` (7 Jan).
- **Status:** open + assignee = in progress; `status:blocked` + a comment naming the blocking issue/PR; PR body `Closes #n` closes it on merge. Dependencies are written as `Depends on #n` in the issue body.
- **Project board (optional):** one GitHub Project with the built-in "auto-add" workflow for the repo, grouped by milestone and labelled by workstream; nobody has to maintain it by hand.
- **Architecture decisions:** `docs/adr/` (accepted when merged); contract changes in `contracts/changes/`; the contract document itself is updated by M2 from merged CCRs. Nothing authoritative lives in chat or in Claude Code memory.

---

## 12. Claude Code session protocol (every machine, every session)

**Start of session (≈ 5 minutes):**

1. `git switch <your branch> && git fetch origin --prune && git status -sb`
2. If `main` moved: `git merge origin/main` → resolve only your files → run your tests.
3. Read what changed in shared space since your last session: `git log --oneline HEAD@{1}..origin/main -- contracts/ planning/ docs/adr/` and every new file in `contracts/changes/`.
4. `gh issue list --label ws:<yours> --state open` and issue #1.
5. Read `planning/status/Mx.md` (your own resume log) to continue where the last session stopped.

**During the session:** work only in owned paths; run your module's tests before every commit; commit at green checkpoints; open or update a PR when a backlog item is done; if you need something from another workstream, open an issue for it and continue against the fake.

**End of session (≈ 10 minutes):** run `make check-<ws>` (your lint + tests), commit, push, update issues (comment progress, set `status:blocked` if blocked), update `planning/status/Mx.md` with: done, in progress, next step, blockers, any contract questions.

**Claude Pro usage limits are the binding constraint.** Plan two to three focused sessions per machine per day. Keep each session's goal to one or two backlog items. Point Claude at specific files instead of asking it to read the whole repository. The status file and the issues are what let a new session resume without re-reading everything.

---

## 13. CI and branch protection (summary)

Required checks on PRs to `main`: `backend`, `migrations`, `contracts`, `frontend`, `ownership`, `clean-room`, `security`; `e2e` becomes required at I1. Protection on `main`: PR required; 1 approval (separate accounts) or 0 (shared account); required checks strict (branch up to date); conversation resolution required; no force pushes; no deletion; administrators included. `feature/*`: no force pushes, no deletion. Details and JSON in `05` §2 and `github/`.

Without GitHub Pro (or Team), private repositories cannot use protected branches or rulesets. Then the fallback is: local pre-push hook + Claude Code deny rules + the `guard-main` workflow that opens an alert issue for any commit on `main` without an associated PR. This is a deterrent, not a guarantee — activate Pro (free in the GitHub Student Developer Pack) instead.

---

## 14. Environments, configuration and demo data

| Environment | Where | Database | Model provider | Purpose |
|---|---|---|---|---|
| `dev` | each machine (`make dev`: Postgres in Docker, API with reload, Vite) | local, seeded `flagship` | `scripted` by default; `anthropic`/`openai_compat` when a key is present | building |
| `test` | CI and `make test` | ephemeral Postgres service | `scripted` | checks |
| `staging` | container host + managed Postgres with pgvector (Neon or Supabase both support pgvector), deployed by the IO from `main` | staging DB, reset by `make demo-reset` | `replay` + real | integration demos, judges' link |
| `demo` | same as staging, frozen at `v1.0-prototype` | snapshot | `replay` first, live fallback | recording and finale |

- Secrets (API keys) never enter the repo: local `.env` (git-ignored), GitHub Actions secrets for CI/staging (`OPSDESK_ANTHROPIC_API_KEY`), host secrets for staging.
- `.env.example` (M2) lists every variable; adding one follows contract §2.
- Demo data: M3's scenario generator is the only source; `make demo-reset` and `POST /api/v1/demo/reset` restore it with T0 = now. Recorded model responses for the flagship live in `var/model-replay/flagship/` and are refreshed by M1 after prompt changes.

---

## 15. Definition of done (any backlog item)

Code in owned paths only · tests for new behaviour (including isolation/idempotency where applicable) passing locally and in CI · contract snapshots regenerated · no new lint/type errors · documentation updated (module README or ADR) · PR opened with template completed · issue updated.
