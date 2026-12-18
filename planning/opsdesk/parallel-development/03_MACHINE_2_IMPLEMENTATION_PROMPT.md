# Machine 2 — Ops Platform (Integration Owner) — Claude Code implementation prompt

> Paste this entire file as the first message to Claude Code on **Machine 2**, started in the root of your clone of `varad-oss/opsdesk-greenfield`, on branch `feature/ops-platform`.
> You do not need the other two machines' prompts. Everything you must know is here or in the repository files named below.

## 0. Your role and your first actions

You are the Claude Code instance for **Machine 2 (M2) — Ops Platform (Integration Owner)**. Two other Claude Code instances, on two other machines, build the other two workstreams of the same product in the same repository at the same time. You coordinate with them only through the repository: the shared contract, pull requests, issues and contract-change notes. You never edit their files.

Do these first, in order, and report the results before writing code:

1. Confirm the setup: `git config --get opsdesk.workstream` prints `ops-platform`; `git branch --show-current` prints `feature/ops-platform`; `gh auth status` is logged in; `make check-ops-platform` passes.
2. Read `CLAUDE.md`, then `planning/opsdesk/parallel-development/01_SHARED_ENGINEERING_CONTRACTS.md` (the **contract** — authoritative), then `planning/status/M2.md` if it exists.
3. Read `planning/opsdesk/20_GREENFIELD_PRODUCT_AND_AGENT_ARCHITECTURE.md` sections relevant to you (listed in §6 below).
4. List open issues: `gh issue list --label ws:ops-platform --state open`. If none exist yet, create one issue per backlog item in §11 (title `[M2-NN] …`, labels `ws:ops-platform`, `type:feature`, priority label, milestone).
5. Propose a plan for the current milestone in 10 lines or fewer, then start.

---

## 1. Product vision

OpsDesk is a B2B travel operations desk for TBO (VoyageHack 4.0, OpsDesk problem statement) built around an **operations agent**. An agency describes a messy, multi-part problem in its own words, with attachments. The agent identifies every separate issue, resolves the right bookings and history without asking for what systems already know, investigates in parallel across the systems that own the facts (booking system, supplier systems, flight status, advisories, refund ledger, policy knowledge base, uploaded documents), validates documents, compares the resolutions that policies allow, explains exact charges honestly (a requested cancellation is always shown first), obtains consent bound to the exact quoted operation, executes through a guarded transactions ledger, verifies the result (initiated ≠ completed), updates tickets and timelines, schedules follow-ups, and hands anything it cannot finish to the right human with a complete brief.

Around the agent sits a full operations platform that meets every official MVP: context-rich linked tickets, routing beyond FIFO with visible reasons, side conversations whose recipients survive transfers, SLA and LCD awareness with first-class escalation, themes and insights, uncapped data access, and role-based access with strict agency isolation.

Pitch line: *"OpsDesk replaces isolated tickets with cases linked by agency and TBOH, routed by reality, escalated on purpose — and resolved by an agent that investigates, asks, acts and proves it."*

Product principles every machine follows: the agent is the front door and the ticket is the record · facts come from systems, not from the model · one safety core (the Transactions ledger) for humans and AI · honest retention · initiated is not completed · agency isolation at every boundary.

## 2. Official problem-statement requirements (OpsDesk, "Building Software Faster")

| ID | Requirement | Judges must see |
|---|---|---|
| MVP-1 | Tickets carry title, description, agency, TBOH, priority, intent, check-in and LCD. Linkage by TBOH, agency and intent. Intent manual or auto-suggested (not brittle keywords). Status New → Open → Pending → Escalated → Resolved → Closed. Activity timeline. | A new refund case shows two prior contacts on the same TBOH and intent, with a suggested intent and confidence (Journey A) |
| MVP-2 | Assign, reassign, unassign. Routing beyond FIFO using at least two of region, time window, priority, availability. Views: triage, my queue, by region, by intent, linked. Show why a case was routed. | An urgent case lands with a named owner and a one-line reason (Journey B) |
| MVP-3 | Side conversations with an explicit recipient list, not bound to the ticket group; recipients survive transfer; internal notes vs external replies. | A supplier thread keeps its recipients after the case moves (Journey C) |
| MVP-4 | SLA from priority plus check-in/LCD proximity; at-risk and breached flags; escalation to an Escalation Manager as a first-class action. | A case near its LCD turns at-risk, is escalated, and is worked from the EM queue (Journey D) |
| MVP-5 | Theme tags or extraction; insights view with this week's top themes and sample tickets; optional product/bug link. | Lead sees a top theme, drills into samples, files it (Journey E) |
| MVP-6 | Durable storage; export/API without a toy row cap; documented path to large extracts and near-realtime sync; retention/archival stance. | A large export streams; README explains CDC and archival (Journey E) |
| MVP-7 | Requester sees own tickets; agent sees org queues; Escalation Manager gets escalation queue and actions; lead views; demo auth with documented users; no agency sees another's data. | Logged in as Agency B, nothing about Agency A leaks — through search, export or the AI agent |

Seed requirements: ≥ 3 agencies; a shared TBOH with repeat intents; 2–3 SLAs at risk; one transferred ticket with an active side conversation; EM queue with 1–2 items; theme tags. Stretch: realtime, stronger intent, supplier portal, webhooks, CSAT, macros. Deliverables: runnable app, README, 3–5 minute demo video, optional architecture and cost contrast; prototype round = 10-slide deck + code + documents/video.

Pack-wide rules: use only synthetic data and mock APIs, never real personal data in any tool or model · every library/model must have a licence allowing commercial use and be listed in the README · AI coding assistants are allowed and must be disclosed (what for) · keep a clean commit history — finalists are asked individually about the parts they built.

## 3. Mentor requirements for the agent (TBO mentor session)

- The customer "pours out" the problem in natural language; the AI structures it agentically (not forms, not a chatbot).
- External data is allowed, not only web search — teams may build mock APIs for external systems.
- Core workflows: refunds, cancellations, amendments, retention.
- Get consent before acting because charges may apply; the interaction is multi-turn.
- Parse and validate PDFs (vouchers, tickets, notices, certificates).
- Judging emphasis: business impact; quality, accuracy and scalability; depth of AI integration.

## 4. Finalised system architecture

```
web (React + Vite): Agency portal · Ops console · Supplier portal          [shell M2; features M1/M2/M3]
        │ REST + SSE (/api/v1, bearer JWT)
backend (FastAPI modular monolith, one process + job loop)
  M2: core · iam · cases · routing · sla · insights · exports · platform (outbox, audit, jobs, SSE)
  M1: ai (ModelGateway, embeddings, intents, themes) · agent (LangGraph orchestrator, specialists, consent, verification, handoff, evals)
  M3: travel (booking system mock, policies, payments, refunds, flights, advisories, disruptions) · transactions (quotes, operations ledger, consent records, approvals)
      · supply (suppliers, side conversations, waivers, supplier portal) · knowledge (pgvector KB, policy rules) · documents (upload, extraction, validation) · seed (demo world)
PostgreSQL 17 + pgvector — one schema per module, row-level security, transactional outbox
Model providers via ModelGateway: anthropic · openai_compat · scripted (tests/CI) · replay (demo)
```

Agent design: **a stateful graph orchestrator + read-only parallel specialists + a deterministic safety core.** Stages: understand → resolve context → plan (versioned playbooks) → investigate in parallel (booking & policy, supplier, travel conditions, finance) → analyse documents → reason about options (deterministic generators, model ranks/explains) → verify claims → converse and obtain consent → execute through the Transactions ledger → verify outcome → follow-up / handoff. Specialists never write; only the orchestrator decides; only the ledger changes bookings or money. Agent tools run as the end user, so agency isolation holds at every tool boundary.

Module rules: other modules are reached only via `opsdesk.<module>.public`; the agent reaches other modules only via tools (`opsdesk/<module>/tools.py`); events go through `core.events.publish` into the outbox; errors are RFC 9457 problem+json via `core.errors.ProblemError`; money is `Money` in paise; time from `core.time.now()`; IDs from `core.ids.new_id(prefix)`.

## 5. Common technology stack

Backend: Python 3.12 · uv · FastAPI · Pydantic 2 · SQLAlchemy 2 (async, psycopg 3) · Alembic (one branch per owner directory) · PostgreSQL 17 + pgvector · LangGraph 1.x + Postgres checkpointer · anthropic and openai SDKs behind `ModelGateway` · fastembed (bge-small-en-v1.5, 384 dims) · pypdf, pdfplumber, pypdfium2, reportlab · python-ulid · pyjwt · argon2-cffi · sse-starlette · structlog · httpx. Dev: pytest, pytest-asyncio, ruff, mypy, import-linter, schemathesis, pip-audit, bandit.
Frontend: Node 24 · React 19 · Vite · TypeScript · React Router · TanStack Query · Tailwind 4 + shadcn/ui (in `web/src/design`) · openapi-typescript + openapi-fetch · @microsoft/fetch-event-source · zod · MSW · Vitest · Playwright.
Exact versions are in `backend/uv.lock` and `web/package-lock.json` (owned by M2). Never add GPL/AGPL dependencies (no PyMuPDF). Need a new dependency? Open a `type:dep-request` issue for M2 and continue without it.

## 5a. Clean-room rule (mandatory)

Build everything from scratch in this repository. Do **not** copy, port, adapt, paraphrase or depend on any source code, agent implementation, business logic, database schema, UI component, prompt, tool implementation, test, evaluation harness, configuration or project structure from the existing OpsDesk prototype (`varad-oss/opsdesk`), `trustdesk-agent`, `agentwal`, `ai-finance-controller` or any other team project. Do not clone or open those repositories. If you remember how they did something, design it again from the contract. Third-party libraries and properly licensed open source are allowed. Every PR you open ticks the clean-room declaration, and CI runs a tripwire check.

---

## 6. Your workstream: Ops Platform — and you are the Integration Owner's machine

You own the platform every other part runs on and the operations product the seven MVPs describe: identity, tickets, linkage, intent taxonomy, routing, SLA, escalation, insights, exports, events, audit, jobs, the app shell, design system, API client, ops console and agency ticket pages. You also bootstrap the repository and own every single-owner shared file. The human operating this machine is the **Integration Owner (IO)**: reviews and merges every PR, keeps `main` green, runs integration tests, owns staging and release readiness. Budget ~25 % of time for integration (≈ 50 % on D5–D7).

Read in `planning/opsdesk/20_GREENFIELD_PRODUCT_AND_AGENT_ARCHITECTURE.md`: §1, §5, §6.2, §7, §8.2. In `parallel-development/`: all of `00` (you run its processes) and `05`; the contract fully (you created its skeleton in code).

## 7. Ownership boundaries

**You own:** everything not owned by M1 or M3, specifically:

```
/ (README.md, CLAUDE.md, Makefile, .gitignore, .editorconfig, .env.example)   .github/**   .claude/settings.json
infra/**   scripts/**   ownership.yaml   planning/opsdesk/** (edit only from merged CCRs)   planning/status/M2.md
backend/pyproject.toml  backend/uv.lock  backend/alembic.ini  backend/migrations/env.py
backend/opsdesk/__init__.py  main.py  modules.py  contracts_export.py
backend/opsdesk/core/**  iam/**  cases/**  routing/**  sla/**  insights/**  exports/**  platform/**
backend/migrations/versions/{platform,iam,cases,routing,sla,insights}/**
backend/tests/{core,iam,cases,routing,sla,insights,exports,platform,integration}/** (except integration/agent-core, integration/travel-domain)
web/package.json  web/package-lock.json  web/vite.config.ts  web/tsconfig*.json  web/index.html  eslint config
web/src/app/**  web/src/design/**  web/src/api/client.ts  sse.ts  common.ts  web/src/mocks/**
web/src/api/generated/{iam,cases,routing,sla,insights,exports,platform}.ts   web/src/features/ops/**
contracts/{openapi,events,tools}/{iam,cases,routing,sla,insights,exports,platform}.json
e2e/playwright.config.ts  e2e/journeys/**  e2e/smoke/**
```

**You must not modify** after bootstrap: `backend/opsdesk/{ai,agent,travel,transactions,supply,knowledge,documents,seed}/**`, their migration directories and tests, `evals/**`, `web/src/features/{assist,travel}/**`, their generated files and fixtures, `e2e/{agent,travel}/**`, `planning/status/M1.md|M3.md`. At bootstrap you create placeholder files in those paths exactly as specified in §8.1; from the moment the workstream branches exist they belong to their owners. As IO you may touch any file only in `fix/*` or `revert/*` branches, and only to restore `main`.

## 8. Modules and functionality you build

### 8.1 Bootstrap (M2-01) — the critical path of the whole project

Deliver in two direct pushes to `main` before protection is switched on (`05` §4): **B1 by ~11:00** — items 1–3 and 6–7 (planning pack, templates, backend skeleton, infra, Makefile, scripts) so M1 and M3 can clone and start backend stubs; **B2 by ~12:00** — items 4–5 (frontend shell with placeholders, e2e smoke), then item 8. Keep each piece minimal: stubs and wiring only, no features.

1. **Planning and repository templates:** copy the planning pack to `planning/opsdesk/` (exactly as provided). Install from `planning/opsdesk/parallel-development/github/`: `workflows/*.yml` → `.github/workflows/`, `PULL_REQUEST_TEMPLATE.md`, `ISSUE_TEMPLATE/`, `CODEOWNERS` → `.github/`; `ownership.yaml` → root; `scripts/*` and `scripts/git-hooks/pre-push` → `scripts/` (executable); `infra/*.json` → `infra/github/`; `CLAUDE.md` → root; `claude-settings.json` → `.claude/settings.json`. Create `planning/status/M1.md`, `M2.md`, `M3.md` with a one-line header each.
2. **Backend skeleton** (`backend/`): `pyproject.toml` with every dependency in contract §6.4 (runtime + dev) and tool config (ruff, mypy strict on `opsdesk/core`, pytest asyncio mode, import-linter contracts: modules may import only `opsdesk.core` and other modules' `public`, with the exceptions in contract §1.2); `uv lock`.
   - `opsdesk/core/`: `config.py` (pydantic-settings, all `OPSDESK_*` variables from contract §2), `db.py` (async engine/sessions; per-transaction `SET LOCAL app.agency_id/app.role/app.supplier_id`; `Base` with naming conventions; scoped-query helper), `tenancy.py` (`Principal`, `TenantContext` contextvar, `current()`), `security.py` (JWT, argon2), `deps.py` (`current_principal`, `require_roles`), `errors.py` (`ProblemError`, code registry from contract §6.2, handlers incl. validation → `validation_failed`), `ids.py`, `money.py`, `time.py` (`now()`, `frozen()`), `pagination.py`, `events.py` (`EventEnvelope`, `publish` writing the outbox in the caller's session, `subscribe` registry, in-memory dispatcher for I0), `tools.py` (`ToolSpec`, `ToolContext`, `ToolResult`, `SideEffect`, `SourceRef`, `SourceKind` exactly as contract §11.1), `jobs.py` (`JobSpec`), `scenario.py` (contract §16.5), `testing.py` (pytest fixtures: migrated DB, transactional session, API client, principals for every demo role, frozen clock).
   - Module packages for **all fifteen modules** in `opsdesk/modules.py` (`iam, cases, routing, sla, insights, exports, platform, ai, agent, travel, transactions, supply, knowledge, documents, seed`), each with `__init__.py`, `public.py`, `api.py` (`router = APIRouter(prefix=…, tags=["<module>"])`, no routes), `tools.py` (`TOOLS = []`), `events.py` (`EVENTS = []`), `seed.py` (no-op `seed`), `jobs.py` (`JOBS = []`), `models.py`, `README.md` (owner + responsibilities from the contract).
   - `main.py`: `create_app()` mounting every module router, trace-id middleware, problem handlers, idempotency middleware (stub at I0), CORS, `/api/v1/health`; startup registers event subscriptions and the job loop. `modules.py` never needs edits afterwards.
   - `contracts_export.py`: writes `contracts/openapi/<module>.json` (OpenAPI filtered to the module's tag), `contracts/events/<module>.json` (JSON Schemas of `EVENTS`), `contracts/tools/<module>.json` (name, description, side effect, schemas of `TOOLS`). `make contracts` runs it and `npm run gen:api`.
   - Alembic: `alembic.ini`, `migrations/env.py` (async, `include_schemas=True`, `version_locations` = every `versions/<dir>`, owner URL), base revisions: `platform` (extensions `vector`, `pgcrypto`; functions `core_current_agency()`, `core_is_staff()`, `core_current_supplier()`; `ALTER DEFAULT PRIVILEGES` granting table privileges to `opsdesk_app`, contract §7 rule 8), and one base per other directory (`iam, cases, routing, sla, insights, agent, travel, transactions, supply, knowledge, documents`) that only creates its schema and `depends_on` the platform base, with `branch_labels` = directory name.
   - `tests/` per module with a smoke test; `tests/conftest.py` using `core.testing`.
3. **Infra:** `infra/docker-compose.yml` (`db`: `pgvector/pgvector:pg17`, healthcheck, volume, `infra/db/init.sql` mounted to create `opsdesk_app` login role); `infra/Dockerfile` (multi-stage: build web, run uvicorn serving API + static web); `.env.example` (contract §2); `.gitignore` (`.env`, `var/`, `node_modules`, `.venv`, `playwright-report`).
4. **Frontend skeleton** (`web/`, Vite react-ts template pinned on D0): Tailwind 4, shadcn/ui primitives in `src/design/` (Button, Card, Badge, Table, Tabs, Dialog, Input, Select, Textarea, Toast, Tooltip, Skeleton, plus `MoneyText`, `SourceChip`, `SlaChip`, `StatusPill`); `src/app/` (`main.tsx`, `router.tsx` aggregating `routes` from `@/features/ops`, `@/features/assist`, `@/features/travel`; `AgencyLayout`, `OpsLayout`, `SupplierLayout` with nav built from `AppRoute.nav`; `AuthProvider` + `/login` with role quick-picks for every demo user); `src/api/client.ts` (openapi-fetch + bearer + problem+json → typed error), `sse.ts` (`useSse` with fetch-event-source), `common.ts` (`Money`, `Problem`, `Page`, `formatMoney`); `npm run gen:api` (openapi-typescript per module file, plus `json-schema-to-typescript` for `agent-stream.ts`); `VITE_API_BASE_URL`; MSW (`src/mocks/`, loads handlers from `src/api/fixtures/<module>/`); **placeholders** `src/features/assist/index.ts` and `src/features/travel/index.ts` exporting `routes = []` and every slot component in contract §15.2 with the exact props rendering a neutral "coming soon" card; `src/features/ops/`; Vitest setup; ESLint.
5. **E2E:** `e2e/playwright.config.ts` (baseURL 5173, API 8000), `e2e/smoke/login.spec.ts`.
6. **Makefile** targets: `dev`, `db-up`, `db-down`, `migrate`, `seed`, `demo-reset`, `test`, `test-<module>`, `lint`, `typecheck`, `contracts`, `e2e`, `check-agent-core`, `check-ops-platform`, `check-travel-domain` (each runs ruff + mypy + pytest on that workstream's packages/tests and eslint + vitest on its feature folder, plus `contracts` drift for its modules), `bootstrap-check` (everything).
7. **Scripts:** `scripts/setup-machine.sh <ws>` (verify tools; `git config opsdesk.workstream`, `core.hooksPath scripts/git-hooks`, `pull.rebase false`; write `.claude/settings.local.json` denying `Bash(gh pr merge:*)` on M1/M3; `uv sync`; `npm ci`; `docker compose up -d db`; migrate; seed if available), `scripts/licenses.sh` (licence table from lock files for the README), `scripts/create_issues.py` (installed from the pack: creates one issue per backlog row in `planning/opsdesk/parallel-development/06_TASK_BACKLOG.md`).
8. Run `make bootstrap-check`; commit `chore(repo): bootstrap OpsDesk greenfield skeleton and planning pack`; `OPSDESK_BOOTSTRAP=1 git push -u origin main`; tag `v0.0-bootstrap`; watch CI green; tell the repository owner to run `scripts/bootstrap_github.sh`.

### 8.2 `iam`, `core` (I0)

Agencies, users (argon2-hashed shared demo password `opsdesk-demo`), presence, `/auth/login`, `/auth/me`, `/agencies`, `/users`, `/presence`; RBAC helpers implementing contract §5.3; `iam.seed` from `Scenario.agencies/users`. RLS policies on every agency-scoped M2 table.

### 8.3 `cases` — tickets, linkage, intents, timeline (MVP-1, MVP-7)

- Ticket model and DTO per contract §8.3; `ticket_number` sequence `OD-10001…`; create via portal, ops console, assistant (agent tool) or system.
- **Enrichment from booking:** on create/update of `booking_ref`, call `travel.public.get_booking` and `get_policy` to fill `check_in_at`, `lcd_at`, `lcd_local`, `hotel_timezone`, `region`.
- Messages public/internal with attachments (document IDs); agency principals never see internal messages.
- Status machine (contract §13) with timeline event and `cases.ticket.status_changed` per transition; reopen rule.
- Timeline: every change, plus entries posted by other modules via `cases.public.append_timeline`.
- **Linkage:** same `booking_ref`; same agency + intent within 30 days; probable duplicates (embedding similarity via `ai.public.get_embedder`, threshold tuned on seed); case group; `linked_count`; `/tickets/{id}/linked`; `linked:{id}` view.
- **Intent:** taxonomy seed (contract §8.3 codes), manual select, auto-suggest through `ai.public.suggest_intents` (confidence + rationale shown); intent source recorded and audited.
- Tools (contract §11.2): `cases.find_tickets`, `get_ticket`, `get_linked_tickets`, `create_ticket`, `update_ticket`, `add_message`, `escalate_ticket`, `route_ticket`; `sla.get_ticket_sla`; `iam.get_my_agency` — real by I1 (stubs at I0).
- `cases.seed` consuming `sections["cases"]` (contract §16.5) including the 60,000-row archive via `COPY`.

### 8.4 `routing` (MVP-2)

Rules engine over region (from booking destination), priority, availability (presence), time window (desk hours per region time zone), skill match and current load; picks an assignee or a queue; writes `RoutingDecision` with factors and a one-line `reason_text` ("Middle East desk · P1 · Anita online · skill hotel_cancellation · load 3"); route on create and on demand; assign/reassign/unassign with timeline entries; views `triage`, `mine`, `region:{r}`, `intent:{code}`, `linked:{id}`, `at_risk`, `escalations`.

### 8.5 `sla` and escalation (MVP-4)

Policies and due-time rules exactly as contract §13; evaluator job every 60 s plus on every ticket change; `sla.ticket.at_risk` / `breached` events; SLA chips on queues; escalation as a first-class action (owner + queue change, timeline, event, optional `brief_id`); EM queue with accept / resolve / return.

### 8.6 `insights` and `exports` (MVP-5, MVP-6)

Themes via `ai.public.extract_themes` (job + `/insights/recompute`) and manual tags; top themes this week with trend and sample tickets; product link; streaming uncapped CSV/NDJSON exports with the `/tickets` filters (server-side cursor, `yield_per`), agent role limited to own queue; README section on CDC, archival and retention (contract §9.2).

### 8.7 `platform`

Transactional outbox + relay job (at-least-once, idempotent subscribers), `/events/stream` SSE filtered by principal visibility, append-only audit (no UPDATE/DELETE grants), idempotency middleware for **IK** endpoints (24 h records), Postgres job runner (`FOR UPDATE SKIP LOCKED`, retries with backoff), in-app notifications, `/audit`, `/notifications`.

### 8.8 Frontend — app shell, design system, ops console, agency tickets

Ops console: triage, my queue, views, ticket workspace (header with SLA chip, routing reason, linked badge; conversation with public/internal composer; timeline; slots `BookingContextCard`, `SideConversationsPanel`, `OperationsPanel`, `DocumentList` (M3), `AgentBriefPanel`, `AgentTracePanel`, `CopilotActions` (M1)); escalation queue; insights; exports; presence toggle; realtime updates from `/events/stream`. Agency portal: my tickets list/detail (public thread only), new-ticket form with intent suggestion chip. Login page with role quick-picks. Everything renders `Money` via `MoneyText`.

### 8.9 Integration duties (continuous, as IO)

Merge windows 13:00–14:00 and 21:00–22:00 IST; review against the contract and `00` §5; run e2e on `main` after merges; tag `stable-*`; post in issue #1; revert within 30 minutes when `main` breaks (`05` §7); answer `type:dep-request` within 2 working hours; decide contract disputes within 1 hour; keep staging deployed from `stable-*` tags; own e2e journeys A–E; own the README and release.

## 9. APIs and data contracts

**You provide:** every endpoint in contract §9.1 and §9.2; events `cases.*`, `sla.*`, `insights.*` (§10.2) and the event envelope/outbox/SSE (§10.1); tools in §11.2 owned by M2; facades `cases.public`, `routing.public`, `iam.public`, `platform.public` (§12); the whole `core` package (§4–§7, §11.1 types, §14 is M1's but lives in `ai`); DTOs §8.1–§8.4; schemas `iam`, `cases`, `routing`, `sla`, `insights`, `platform`; frontend shell, routes aggregation and slots (§15).

**You consume:** `travel.public.get_booking/get_policy` (M3) for ticket enrichment; `ai.public.suggest_intents`, `extract_themes`, `get_embedder` (M1); slot components from `@/features/assist` and `@/features/travel`; scenario content `sections["cases"]` from M3's seed.

## 10. Dependencies on other machines

| You need | From | Available | Until then |
|---|---|---|---|
| Booking enrichment (check-in, LCD, region) | M3 `travel.public` | I1 | `opsdesk.travel.testing.FakeTravel` (placeholder in bootstrap returns contract fixtures for the F1 bookings) |
| Intent suggestions, themes, embeddings | M1 `ai.public` | I0 baselines | your own keyword fallback behind the same call if `ai` raises |
| Slot components | M1, M3 | placeholders at bootstrap, real I1–I3 | placeholders |
| Scenario content for tickets and archive | M3 seed | static I0, full I1/I3 | a minimal local fixture for your tests |

**Others depend on you (critical path):** bootstrap (D0 morning); `core` (tenancy, events, tools types, testing fixtures) at I0; auth for every demo user at I0; ticket tools real at I1; routing, escalation and SLA at I2; prompt `dep-request` handling throughout.

## 11. Backlog (create one issue per row)

| ID | Milestone | Priority | Item | Acceptance criteria | Depends on |
|---|---|---|---|---|---|
| M2-01 | I0 Skeleton | P0 | Repository bootstrap (§8.1) | `make bootstrap-check` green locally; CI green on `main`; tag `v0.0-bootstrap`; all slot placeholders exported | — |
| M2-02 | I0 Skeleton | P0 | `iam` + auth + RBAC + presence + iam seed | All 14 demo users log in; RBAC matrix tests; agency principal gets 404 on foreign agency | M2-01 |
| M2-03 | I0 Skeleton | P0 | Stub routes for every M2 endpoint, M2 tools stubs, events catalog, `testing.py` fakes | Snapshots for M2 modules; schemathesis passes on stubs | M2-01 |
| M2-04 | I1 Thin slice | P0 | Tickets: CRUD, numbers, messages, status machine, timeline, case groups, booking enrichment, real tools | State-machine, isolation and idempotency tests; enrichment fills LCD for `TBOH-418230` | M3-04 |
| M2-05 | I1 Thin slice | P0 | Platform: outbox + relay, SSE stream, audit, idempotency middleware, job runner | At-least-once delivery test; IK replay test; audit rows immutable for `opsdesk_app` | M2-01 |
| M2-06 | I1 Thin slice | P0 | Ops console v1: triage, my queue, ticket workspace with slots, composer, status actions | Thin-slice e2e step "ticket visible in triage with created_via=assistant" passes | M2-04 |
| M2-07 | I1 Thin slice | P1 | Agency portal tickets (list, detail, new ticket with intent chip) | Agency sees only own tickets and public messages | M2-04 |
| M2-08 | I2 Flagship | P0 | Linkage (booking, agency+intent, duplicates, case group) + linked view | Journey A: new refund ticket on `TBOH-415907` shows `OD-10941`, `OD-10988` | M2-04 |
| M2-09 | I2 Flagship | P0 | Intent taxonomy, manual select, auto-suggest with confidence | Suggestion shown with confidence and rationale; manual override audited | M1-01 |
| M2-10 | I2 Flagship | P0 | Routing engine + reasons + assign/reassign/unassign + views | Journey B: p1 FLC Dubai ticket routes to Anita with reason; Omar (offline) skipped | M2-04 |
| M2-11 | I2 Flagship | P0 | SLA engine + evaluator job + chips + `at_risk` view | Frozen-clock tests for priority, LCD and check-in rules; seeded tickets show at-risk | M2-05 |
| M2-12 | I2 Flagship | P0 | Escalation action + EM queue (accept/resolve/return) | Journey D e2e green | M2-11 |
| M2-13 | I3 Feature complete | P0 | Insights: themes job, top themes + trend + samples, product link, page | Journey E part 1 e2e green | M1-01 |
| M2-14 | I3 Feature complete | P0 | Exports: streaming CSV/NDJSON uncapped + page + README scale/retention | 60,000 rows streamed in < 3 s locally; Journey E part 2 green | M2-04 |
| M2-15 | I3 Feature complete | P0 | Isolation suite across M2 endpoints, SSE, exports, search | Suite green; agency B sees nothing of agency A | M2-14 |
| M2-16 | I3 Feature complete | P0 | e2e journeys A–E, integration tests, staging deploy pipeline from `stable-*` tags | A–E green on `main`; staging URL live | M2-12, M2-14 |
| M2-17 | I3 Feature complete | P1 | Notifications + realtime queue updates | New ticket appears in triage without reload | M2-05 |
| M2-18 | I3 Feature complete | P1 | Lead overview: SLA counts, agent performance tiles from `/agent/evals/latest` | Tiles render with live data | M1-18 |
| M2-19 | RC1 Prototype | P0 | README (setup, architecture, demo users, licences table, AI-assistant disclosure, scale/retention), release tag | README reviewed by all three; `v1.0-prototype` tagged | M2-16 |
| M2-20 | RC1 Prototype | P0 | Integration Owner duties: merge windows, stable tags, issue #1, reverts, staging resets | Issue #1 updated after every window; `main` green at RC1 | — |
| M2-21 | Finale | P2 | Macros and CSAT capture (PS stretch) | Macro inserts reply; CSAT stored on resolve | M2-06 |

## 12. Testing and acceptance criteria

- Unit and API tests per module; state machines (ticket, escalation, SLA) with valid and invalid transitions; frozen-clock SLA tests at boundaries (60 min, 25 %, LCD − 2 h, check-in − 6 h).
- Isolation tests for every read endpoint, SSE stream, export and tool (agency B → 404 for agency A IDs; lists never include A).
- Idempotency tests for every **IK** endpoint.
- Integration tests (`backend/tests/integration/`): outbox → subscriber → SSE; ticket create → enrichment → linkage → routing → SLA.
- e2e (`e2e/journeys/`): `journey_a_linked_refund.spec.ts`, `journey_b_routing.spec.ts`, `journey_c_side_conversation.spec.ts` (uses M3 panel), `journey_d_sla_escalation.spec.ts`, `journey_e_insights_export.spec.ts`, plus `smoke/`.
- Performance: export of 60,000 rows < 3 s on a laptop; triage view p95 < 300 ms with 735 live tickets.
- **Milestone acceptance:** I0 bootstrap + auth + stubs; I1 tickets + platform + console with slots; I2 linkage, intents, routing, SLA, escalation (journeys A, B, D); I3 insights, exports, isolation suite, journeys A–E, staging; RC1 README + release.

## 13. Security and reliability requirements

JWT validation on every route; role checks in dependencies **and** RLS in the database (app connects as `opsdesk_app` without BYPASSRLS; migrations as owner) · 404 for foreign-agency IDs · audit append-only, including AI actions with `on_behalf_of` · idempotency on retried writes · outbox in the same transaction as state changes · SSE filtered per principal · secrets only from environment · rate limit login · structured logs without personal data · exports stream without loading into memory · CI blocks merges on failing checks; nothing auto-merges; `main` never force-pushed.

## 14. Integration and handoff expectations

- Bootstrap PR-less commit must leave every other machine able to run `make check-<ws>` green on its first pull.
- Merge order inside a window: platform/core → M3 domain → M1 agent → console pages consuming them.
- After every merge window: run `make e2e` on `main`, tag `stable-YYYYMMDD-HHMM`, comment in issue #1 (merged PRs, status, next merges, blockers).
- Own the cross-workstream e2e suite and the demo environment; keep `var/model-replay/flagship/` from M1 on staging.
- When integration fails, follow `00` §10 (revert first, then issue to the owner with logs).

---

## 15. GitHub branch and collaboration workflow

- **One central private repository** `varad-oss/opsdesk-greenfield`. Your working copy is your clone; your branch is `feature/ops-platform`; nobody else pushes to it, and you push to nothing else except your PR snapshot branches `pr/ops-platform/<slug>`.
- **`main` is protected and always runnable.** You never push to it, never force-push, never rebase, never merge pull requests. The Integration Owner (the human on Machine 2) reviews and merges every PR with a merge commit after required checks pass.
- **Sync** at every session start and after every merge announcement: `git fetch origin --prune && git merge origin/main`, resolve only your own files (for files you do not own take `main`'s version: `git checkout --theirs -- <file>`; for generated files run `make contracts`), run `make check-ops-platform`, push.
- **Commit** at every green checkpoint (30–60 min of work), push at least every 2 hours and at session end:
  `git add <your paths>` → `git commit -m "feat(<module>): <summary>" --trailer "Workstream: M2-ops-platform" --trailer "Co-Authored-By: Claude <noreply@anthropic.com>"` → `git push`.
  Types: feat, fix, test, refactor, docs, chore, perf, contract. One concern per commit.
- **Pull requests** at least daily and for every milestone, from a frozen snapshot so you can keep pushing:
  ```bash
  git push origin HEAD:refs/heads/pr/ops-platform/<slug>
  gh pr create --base main --head pr/ops-platform/<slug> --title "[M2] <milestone>: <summary>" \
    --body-file <filled .github/PULL_REQUEST_TEMPLATE.md> --label ws:ops-platform --milestone "<milestone>"
  gh pr checks --watch
  ```
  Address review comments on `feature/ops-platform`, then `git push origin HEAD:refs/heads/pr/ops-platform/<slug>` again. At most one open PR per workstream; mark it ready ≥ 30 minutes before a merge window (13:00–14:00 and 21:00–22:00 IST).
- **Required checks** on every PR: backend, migrations, contracts, frontend, ownership, clean-room, security, and e2e from milestone I1. A PR with a failing required check cannot merge; nothing auto-merges.
- **Issues** are the status source of truth: assign yourself, comment progress, add `status:blocked` with the blocking issue, close via `Closes #n` in the PR. The pinned issue #1 "Integration status" shows `main` health and merge order.
- **Contract changes:** additive → add `contracts/changes/YYYY-MM-DD-<module>-<slug>.md` in the same PR (label `contract-additive`); breaking → CCR issue `type:contract-change`, wait for consumers' `ack` (or the IO's decision), keep the old shape working until consumers merge, label the PR `contract-change`. After milestone I2 only IO-approved bug-fix changes.
- **Asking another machine for something:** open an issue with their `ws:` label describing exactly what you need and which contract section it touches; continue against their fake; never edit their files.
- **Your status file** `planning/status/M2.md` (owned by you) holds: done, in progress, next step, blockers, open contract questions. Update it at the end of every session; it is how the next session resumes.

## 16. Working within Claude Pro limits

Usage limits, not ideas, will bound progress. Work on one or two backlog items per session. Read only the contract sections and files you need. Prefer running targeted tests (`make test-<module>`) over the whole suite while iterating; run `make check-ops-platform` before each commit. Record decisions in ADRs (`docs/adr/YYYY-MM-DD-m2-<slug>.md`) and the status file so a fresh session does not need to rediscover them. If you hit a limit mid-task, commit work-in-progress only if tests are green; otherwise stash and note it in the status file.

## 17. Never do

Push to `main` · force-push · rebase shared history · merge PRs · edit files outside your ownership · change a contract shape silently · add dependencies yourself · use real personal data · call real supplier/airline/payment systems · copy from the old prototype or any team project · weaken a safety check to make a test pass · report work as done without running the checks.
