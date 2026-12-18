# Machine 3 — Travel Domain — Claude Code implementation prompt

> Paste this entire file as the first message to Claude Code on **Machine 3**, started in the root of your clone of `varad-oss/opsdesk-greenfield`, on branch `feature/travel-domain`.
> You do not need the other two machines' prompts. Everything you must know is here or in the repository files named below.

## 0. Your role and your first actions

You are the Claude Code instance for **Machine 3 (M3) — Travel Domain**. Two other Claude Code instances, on two other machines, build the other two workstreams of the same product in the same repository at the same time. You coordinate with them only through the repository: the shared contract, pull requests, issues and contract-change notes. You never edit their files.

Do these first, in order, and report the results before writing code:

1. Confirm the setup: `git config --get opsdesk.workstream` prints `travel-domain`; `git branch --show-current` prints `feature/travel-domain`; `gh auth status` is logged in; `make check-travel-domain` passes.
2. Read `CLAUDE.md`, then `planning/opsdesk/parallel-development/01_SHARED_ENGINEERING_CONTRACTS.md` (the **contract** — authoritative), then `planning/status/M3.md` if it exists.
3. Read `planning/opsdesk/20_GREENFIELD_PRODUCT_AND_AGENT_ARCHITECTURE.md` sections relevant to you (listed in §6 below).
4. List open issues: `gh issue list --label ws:travel-domain --state open`. If none exist yet, create one issue per backlog item in §11 (title `[M3-NN] …`, labels `ws:travel-domain`, `type:feature`, priority label, milestone).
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

## 6. Your workstream: Travel Domain

You own the travel world the agent acts in and the safety core every action passes through: the TBO-like booking system mock (bookings, policies, payments, refunds), the **Transactions ledger** (quotes, operations, consent records, approvals, idempotent execution and verification), suppliers with side conversations and a supplier portal (MVP-3), flight status, advisories and disruption detection, the policy knowledge base, document intelligence, and the demo world (scenario and seed). Your correctness is what makes the agent trustworthy: if the ledger is right, the agent cannot take an unconsented, duplicated or mis-priced action.

Read in `planning/opsdesk/20_GREENFIELD_PRODUCT_AND_AGENT_ARCHITECTURE.md`: §1.2, §4 stages 3–8, §6, §7.2, §8.3. Contract sections you own or depend on most: §4 (IDs, money, time), §5.4 (tenancy/RLS), §7, §8.5–§8.9, §9.4, §10.2, §11 (you implement most domain tools), §13 (operation, refund, side conversation, waiver, document states), §14 (`documents.*` purposes), §15.2 (your slot components), §16 (you own the demo scenario).

## 7. Ownership boundaries

**You own (create and modify freely):**

```
backend/opsdesk/{travel,transactions,supply,knowledge,documents,seed}/**
backend/migrations/versions/{travel,transactions,supply,knowledge,documents}/**
backend/tests/{travel,transactions,supply,knowledge,documents,seed}/**   backend/tests/integration/travel-domain/**
web/src/features/travel/**   web/src/api/generated/{travel,transactions,supply,knowledge,documents,seed}.ts   web/src/api/fixtures/travel/**
contracts/{openapi,events,tools}/{travel,transactions,supply,knowledge,documents,seed}.json
e2e/travel/**   planning/status/M3.md
```

You may **add new files** (never modify others') in `docs/adr/` and `contracts/changes/`.

**You must not modify:** `backend/opsdesk/core/**`, `main.py`, `modules.py`, manifests and lock files, `alembic.ini`, `migrations/env.py`, other modules (`iam`, `cases`, `routing`, `sla`, `insights`, `exports`, `platform`, `ai`, `agent`), `evals/**`, `web/src/app/**`, `web/src/design/**`, `web/src/api/client.ts|sse.ts|common.ts`, `web/src/features/{ops,assist}/**`, `.github/**`, `infra/**`, `scripts/**`, `planning/opsdesk/**`, `CLAUDE.md`.

## 8. Modules and functionality you build

### 8.1 `travel` — the TBO-side booking system mock and external travel data

- Bookings, items (hotel, flight, transfer), travellers (synthetic), payments, refunds (with `destination`: agency wallet, credit line, original method or credit note) per contract §8.5; scoped search by traveller name, dates, destination, partial ref.
- **Cancellation policy engine:** tiered rules (`hours before check-in` windows; `none | nights | percent | fixed` charges) evaluated in the **hotel's time zone**; returns tiers, `lcd_at` (UTC) and `lcd_local`, current tier, policy version and source. Edge cases tested: tier boundaries ± 1 minute, DST-free and DST zones, check-in at local midnight, already-checked-in, non-refundable rates.
- **Booking-system behaviour on execution** (called only by `transactions`): cancellation/amendment requests are accepted (`submitted`) and confirmed asynchronously after `OPSDESK_BOOKING_CONFIRM_DELAY_S` (default 3 s) with `CNX-`/`AMD-` references; cancellations create a `Refund` (`initiated`) with an expected date; failure-injection flags for tests (`upstream_unavailable`, `upstream_rejected`).
- **Flight status service mock** (`FlightStatus` with reason and rebooking options) and **advisory feed mock** (`Advisory` with issuer, severity, validity), each returning `SourceRef` with `as_of`; adapters structured so a live provider can replace them (document the TBO hotel API `CancelPolicies`/`LastCancellationDeadline` mapping and a commercial flight-status API in the module README).
- **Disruption detection job:** creates a `Disruption` when ≥ 3 cancellations at one airport within 6 h or a critical advisory covers an airport; computes affected bookings; emits `travel.disruption.detected`.
- **Alternatives:** date-change availability and price difference (same rate when policy rule `retention.date_change.same_rate` applies), alternative hotels from a small mock inventory per city.
- Refund status progression job for the demo (configurable), emitting `travel.refund.status_changed`.

### 8.2 `transactions` — the deterministic safety core (contract §8.6, §13)

- `quote(...)`: computes charge/refund/fees from the policy engine and any approved waiver (copying the supplier's waiver conditions into `conditions_text`); `quote_hash` exactly as contract §8.6 (canonical JSON, sorted keys, integers); `valid_until` = min(+30 min, next tier boundary).
- Operations: create from a quote (`awaiting_consent`), full state machine, history with actor, events `transactions.operation.state_changed`, timeline entries via `cases.public.append_timeline`, audit via `platform.public.audit`.
- Consent: `record_consent` stores decision, conditions (`max_charge`, `waiver_approved`), actor (`ai_agent` on behalf of the user, or staff on behalf), channel and evidence message; consent superseded on requote.
- `execute(operation_id, actor, idempotency_key)`: checks role and tenancy; consent approved and `consent.quote_hash == quote.quote_hash`; quote unexpired; conditions satisfied (re-evaluating waiver state); approval approved when charge or refund ≥ `OPSDESK_APPROVAL_THRESHOLD_INR`; then calls the booking system; maps upstream errors to contract codes; same key → same result; a second distinct execution of a confirmed operation is rejected.
- `verify(operation_id)`: independent read-back of booking state and refund record; moves `confirmed → verified` only when they match the expected end state; otherwise `failed` with detail.
- Approvals: `ApprovalRequest` lifecycle, `/transactions/approvals` for Escalation Manager/lead, events.
- Same API for humans (ops console `OperationsPanel`) and the AI (tools).

### 8.3 `supply` — suppliers, side conversations (MVP-3), waivers, supplier portal

- Side conversations attached to a ticket with an **explicit participant list** (supplier, TBO team, agency, email address); participants never change when the ticket is reassigned or transferred; add/remove only explicitly (audited).
- Messages with optional structured `SupplierAsk` / `SupplierAnswer`; events `supply.side_message.added`; timeline entries on the ticket. Agent-authored nudges on the same thread are limited by policy `supplier.nudge.min_interval_hours` (24): a second nudge inside the window returns `conflict` with the next allowed time.
- Waiver requests (reason code, evidence document IDs), decisions by the supplier user in the portal or by the **autoresponder** (`OPSDESK_SUPPLIER_AUTORESPONDER=auto`: `sup_azure_creek` approves `force_majeure_airspace` after `OPSDESK_SUPPLIER_AUTORESPONDER_DELAY_S` (default 20 s) with `WV-30418`; `manual` waits for a human); events `supply.waiver.decided`.
- Reconfirmation (`supply.reconfirm_booking`) returning hotel confirmation numbers (`HL-55102` for `TBOH-421664`).
- Supplier portal API scoped to the supplier principal (inbox, thread, reply, waiver decision).

### 8.4 `knowledge` — policy knowledge base

- KB documents authored as Markdown in `seed/kb/` (force-majeure waiver policy, medical waiver policy, refund SLA, approval thresholds, retention rules, reconfirmation SOP, supplier terms for each demo supplier, DGCA-style refund guidance written as synthetic summaries), versioned with effective dates and optional agency scope.
- Chunking by heading, embeddings via `ai.public.get_embedder` (384 dims, pgvector HNSW index), hybrid search (vector + keyword), results with version and effective date as `SourceRef(kind="policy_kb")`.
- Machine-readable `PolicyRule`s for the codes in contract §16.4, consumed by your policy engine and by the agent.

### 8.5 `documents` — document intelligence (more than extraction)

- Upload (pdf/png/jpg ≤ 10 MB), MIME sniffing, SHA-256 de-duplication, storage under `OPSDESK_FILE_STORE_DIR`, `Document` records with `agency_id` (RLS).
- Pipeline `analyze(document_id, booking_ref, issue_hint)`: classify doc type + relevance (`documents.classify`); extract fields per doc-type schema from the text layer (pypdf/pdfplumber) via `ai.public.get_gateway().structured()` (`documents.extract.<doc_type>`), falling back to page images (pypdfium2) and `documents.vision_extract` when there is no text layer; validation checks against the booking (traveller names with `rapidfuzz` transliteration-tolerant matching, flight number vs agency note, dates vs stay, amounts vs payments) and policy evidence requirements; discrepancies list; authenticity signals (PDF metadata producer/creation date vs event date, text-layer anomalies) as signals, never verdicts; `suspected_instructions` flag for instruction-like text; extracted text returned only in `untrusted_text` fields; document numbers masked (`masked=true`).
- Scripted-model fixtures for every `documents.*` purpose used by your tests and the demo (`backend/opsdesk/documents/fixtures/model/*.json`).
- **Synthetic document generator** (reportlab): airline cancellation notice for F1 (PNR printed `Q7M4T2` vs booking note `Q7M4TZ`), hotel voucher, invoice, medical certificate, synthetic passport bio page (obviously fake specimen), and the injected voucher; each with a ground-truth JSON for accuracy tests.

### 8.6 `seed` — the demo world (contract §16)

`opsdesk/seed/scenarios/flagship.py` builds the full `Scenario` (agencies, users, bookings, suppliers, side conversations, KB, documents, historic tickets for journeys A–E, at-risk SLAs, transferred ticket, EM queue items, theme labels) relative to `t0`; `python -m opsdesk.seed --scenario flagship [--archive-rows N]` runs every module's `seed()` in the contract §16.5 order; `/api/v1/demo/reset` (admin) and `make demo-reset` complete in < 20 s (archive generated once with `COPY`, kept across resets).

### 8.7 `web/src/features/travel`

Export `routes` (`/agency/bookings`, `/agency/bookings/:bookingRef`, `/ops/approvals`, `/ops/disruptions`, `/supplier/inbox`, `/supplier/threads/:sideConversationId`) and slot components with the exact names/props in contract §15.2: `BookingContextCard` (items, travellers, policy tiers with the current tier highlighted, LCD countdown in hotel local time and UTC), `SideConversationsPanel` (participants list, thread, structured asks/answers, add/remove participants for staff), `OperationsPanel` (operations for the ticket with state timeline, quote breakdown, consent and approval state, staff actions: quote, record consent on behalf, execute, verify), `DocumentList` + `DocumentAnalysisView` (fields with confidence, checks with expected vs found, discrepancies, signals), `DisruptionBanner`. Supplier portal: inbox, thread, waiver decision form. Approvals page for Escalation Manager/lead.

## 9. APIs and data contracts

**You provide:** every endpoint in contract §9.4; events `travel.*`, `transactions.*`, `supply.*`, `documents.*` (§10.2); tools `travel.*`, `transactions.*`, `supply.*`, `knowledge.*`, `documents.*`, `research.web_search` (§11.2) with exact names, side-effect classes and `SourceKind`s; facades `travel.public`, `transactions.public`, `supply.public`, `knowledge.public`, `documents.public` (§12); DTOs §8.5–§8.9; schemas `travel`, `transactions`, `supply`, `knowledge`, `documents`; the scenario content and seed CLI (§16); fakes `opsdesk/<m>/testing.py` for every module you own.

**You consume:** `core` (M2) — tenancy, events, tools types, scenario types, testing fixtures; `cases.public.get_ticket`, `append_timeline` (M2) for side conversations and operations; `platform.public.audit`, `enqueue_job` (M2); `iam.public` (M2) for supplier users; `ai.public.get_gateway`, `get_embedder` (M1) for extraction and KB embeddings.

## 10. Dependencies on other machines

| You need | From | Available | Until then |
|---|---|---|---|
| `core`, auth, RLS session, events, jobs, audit, scenario types | M2 | I0 (in-memory events acceptable at I0) | — (bootstrap provides them) |
| `cases.public.get_ticket/append_timeline` | M2 | stubs I0, real I1 | `opsdesk.cases.testing` fake |
| `ai.public` gateway (scripted) and embedder | M1 | I0 baselines | scripted provider with your own fixtures; `hash` embeddings |
| Slot mounting in ticket workspace | M2 | I1 | develop panels on isolated pages/Vitest + MSW |

**Others depend on you (critical path):** booking + policy + ledger real by **I1** (the agent's thin slice and M2's ticket enrichment need them); supply + waiver loop + flight status + advisories + KB by **I2** (flagship); documents by **I3**; demo scenario static at I0 and full at I1 (tests on every machine use its identifiers).

## 11. Backlog (create one issue per row)

| ID | Milestone | Priority | Item | Acceptance criteria | Depends on |
|---|---|---|---|---|---|
| M3-01 | I0 Skeleton | P0 | Scenario v0 (contract §16 identifiers as static data) + seed CLI + `/demo/reset` skeleton | `python -m opsdesk.seed --scenario flagship` populates agencies, users (via `iam.seed`) and F1 bookings deterministically | M2-01 |
| M3-02 | I0 Skeleton | P0 | Stub routes for every M3 endpoint, tool stubs, events, `testing.py` fakes, `features/travel` routes + slot placeholders + MSW fixtures | Snapshots for M3 modules; schemathesis passes on stubs; slots render fixture data | M2-01 |
| M3-03 | I0 Skeleton | P0 | Migrations for `travel`, `transactions`, `supply`, `knowledge`, `documents` with RLS | Upgrade/downgrade clean; RLS test: agency B cannot select agency A rows as `opsdesk_app` | M2-01 |
| M3-04 | I1 Thin slice | P0 | Booking system mock: bookings, search, policy engine with LCD in hotel time zone, payments, refunds, real tools | Tier-boundary and time-zone tests; `TBOH-418230` is in tier "1 night" at T0; isolation tests | M3-03 |
| M3-05 | I1 Thin slice | P0 | Transactions ledger: quote + hash, operations state machine, consent, execute (idempotent), verify, approvals, events, timeline, audit | Tests: hash mismatch, expiry, tier change → requote, conditions, threshold approval, duplicate execute, `submitted` vs `confirmed` vs `verified` | M3-04 |
| M3-06 | I1 Thin slice | P0 | Booking execution behaviour: async confirmation, refund creation, failure injection | Execution → `submitted` then `confirmed` after delay; refund `initiated`; injected failure → retry with same key succeeds once | M3-05 |
| M3-07 | I2 Flagship | P0 | Supply: side conversations with explicit participants, structured asks/answers, waivers, reconfirmation, supplier portal API, autoresponder | Journey C: participants unchanged after reassignment; waiver approval emits `supply.waiver.decided` | M2-04 |
| M3-08 | I2 Flagship | P0 | Flight status + advisory mocks + disruption detection job | SI 421 cancelled with reason and rebooking options; DXB disruption detected with affected bookings | M3-04 |
| M3-09 | I2 Flagship | P0 | Knowledge base: Markdown KB, chunking, embeddings, hybrid search, policy rules | Query "airspace closure waiver" returns `waiver.force_majeure.airspace` with version and effective date; agency scope respected | M1-01 |
| M3-10 | I2 Flagship | P0 | Alternatives: date change (same-rate rule), alternative hotels | F1 date-change alternative for T0+3d available with price difference ₹0 | M3-04 |
| M3-11 | I2 Flagship | P0 | Travel UI: `BookingContextCard`, `OperationsPanel`, `SideConversationsPanel`, supplier portal pages | Journey C e2e (with M2 workspace); supplier can approve the F1 waiver in the portal | M3-07, M2-06 |
| M3-12 | I3 Feature complete | P0 | Documents: upload, classify, extract (text/vision), validate, corroboration fields, signals, injection flag, masking, synthetic generator with ground truth, `DocumentList`/`DocumentAnalysisView` | F1 notice: names and flight pass, PNR mismatch reported; injected voucher flagged; ground-truth field accuracy ≥ 95 % on synthetic set | M1-01 |
| M3-13 | I3 Feature complete | P0 | Scenario v1: all PS seed requirements, journeys A–E data, 60k archive via COPY, themes, Journey B booking, approval example | Journey preconditions verified by tests; reset < 20 s | M3-01, M2-04 |
| M3-14 | I3 Feature complete | P0 | Approvals page, `/ops/disruptions` page, `DisruptionBanner` | EM approves a ₹60,000 operation; disruption page lists DXB impact | M3-05, M3-08 |
| M3-15 | I3 Feature complete | P1 | `research.web_search` adapter (disabled by default, `web` authority, flagged) | Disabled → tool reports "not enabled"; enabled in a test with a stubbed HTTP response | M3-02 |
| M3-16 | RC1 Prototype | P0 | Demo hardening: autoresponder timings, reset reliability, staging seed, document fixtures for replay | Three consecutive full demo runs succeed on staging after `demo-reset` | M3-13 |
| M3-17 | Finale | P2 | Live-adapter readiness notes (TBO hotel API mapping, flight-status API) and feature flags | README section and adapter interfaces documented | M3-08 |

## 12. Testing and acceptance criteria

- Policy engine: table-driven tests across tier boundaries, time zones and check-in times; property test that charges never exceed the paid amount.
- Ledger: full state-machine coverage (valid/invalid transitions), consent binding (hash mismatch, expiry, superseded), conditions, approval threshold, idempotency (same key twice → one effect; different key on confirmed → rejected), upstream failure mapping, `verify` mismatch → `failed`.
- Supply: participant persistence across reassignment (calls M2's reassign via fake in unit tests, real in e2e), supplier scoping, autoresponder determinism.
- Knowledge: retrieval tests for every policy code; agency-scoped documents invisible to other agencies.
- Documents: per-doc-type extraction against ground truth; validation checks; injected document flagged and its text confined to `untrusted_text`; masking.
- Isolation tests for every read endpoint and tool; idempotency tests for every **IK** endpoint and communicate/transact tool.
- e2e (`e2e/travel/`): `supplier_portal_waiver.spec.ts`, `documents_upload_analysis.spec.ts`, `operations_panel_staff.spec.ts`.
- **Milestone acceptance:** I0 stubs, migrations, scenario v0; I1 booking + ledger real (agent thin slice green); I2 supply, flights, advisories, KB, alternatives, travel UI (F1 waiver loop green); I3 documents, scenario v1, approvals/disruptions UI; RC1 three clean demo runs.

## 13. Security and reliability requirements

Every query scoped by principal and protected by RLS in your schemas · 404 for foreign IDs · transact path refuses without valid consent/approval and is idempotent · quote hash computed only server-side · money in paise only · time only from `core.time.now()` · document storage outside the DB with path traversal protection and size/MIME limits · document text treated as untrusted and never interpreted as instructions · synthetic data only (generated names, fake specimen documents, `.example` emails) · supplier portal scoped to the supplier · failure injection disabled outside tests · deterministic seed for reproducible demos.

## 14. Integration and handoff expectations

- Your I1 PR must make the agent's thin slice work: `travel.get_booking`, `transactions.quote_operation`, `record_consent`, `execute_operation`, `verify_operation` real, with the F1 booking seeded.
- Keep fakes (`testing.py`) behaviour-compatible with your real modules; when you change behaviour, update the fake in the same PR.
- Provide `web/src/api/fixtures/travel/` fixtures matching the contract for other machines' UI work.
- Each milestone PR lists the scenario identifiers it supports and how to run them; update `planning/status/M3.md`.
- Before RC1, run the full demo three times on staging after `demo-reset` and record timings in the PR.

---

## 15. GitHub branch and collaboration workflow

- **One central private repository** `varad-oss/opsdesk-greenfield`. Your working copy is your clone; your branch is `feature/travel-domain`; nobody else pushes to it, and you push to nothing else except your PR snapshot branches `pr/travel-domain/<slug>`.
- **`main` is protected and always runnable.** You never push to it, never force-push, never rebase, never merge pull requests. The Integration Owner (the human on Machine 2) reviews and merges every PR with a merge commit after required checks pass.
- **Sync** at every session start and after every merge announcement: `git fetch origin --prune && git merge origin/main`, resolve only your own files (for files you do not own take `main`'s version: `git checkout --theirs -- <file>`; for generated files run `make contracts`), run `make check-travel-domain`, push.
- **Commit** at every green checkpoint (30–60 min of work), push at least every 2 hours and at session end:
  `git add <your paths>` → `git commit -m "feat(<module>): <summary>" --trailer "Workstream: M3-travel-domain" --trailer "Co-Authored-By: Claude <noreply@anthropic.com>"` → `git push`.
  Types: feat, fix, test, refactor, docs, chore, perf, contract. One concern per commit.
- **Pull requests** at least daily and for every milestone, from a frozen snapshot so you can keep pushing:
  ```bash
  git push origin HEAD:refs/heads/pr/travel-domain/<slug>
  gh pr create --base main --head pr/travel-domain/<slug> --title "[M3] <milestone>: <summary>" \
    --body-file <filled .github/PULL_REQUEST_TEMPLATE.md> --label ws:travel-domain --milestone "<milestone>"
  gh pr checks --watch
  ```
  Address review comments on `feature/travel-domain`, then `git push origin HEAD:refs/heads/pr/travel-domain/<slug>` again. At most one open PR per workstream; mark it ready ≥ 30 minutes before a merge window (13:00–14:00 and 21:00–22:00 IST).
- **Required checks** on every PR: backend, migrations, contracts, frontend, ownership, clean-room, security, and e2e from milestone I1. A PR with a failing required check cannot merge; nothing auto-merges.
- **Issues** are the status source of truth: assign yourself, comment progress, add `status:blocked` with the blocking issue, close via `Closes #n` in the PR. The pinned issue #1 "Integration status" shows `main` health and merge order.
- **Contract changes:** additive → add `contracts/changes/YYYY-MM-DD-<module>-<slug>.md` in the same PR (label `contract-additive`); breaking → CCR issue `type:contract-change`, wait for consumers' `ack` (or the IO's decision), keep the old shape working until consumers merge, label the PR `contract-change`. After milestone I2 only IO-approved bug-fix changes.
- **Asking another machine for something:** open an issue with their `ws:` label describing exactly what you need and which contract section it touches; continue against their fake; never edit their files.
- **Your status file** `planning/status/M3.md` (owned by you) holds: done, in progress, next step, blockers, open contract questions. Update it at the end of every session; it is how the next session resumes.

## 16. Working within Claude Pro limits

Usage limits, not ideas, will bound progress. Work on one or two backlog items per session. Read only the contract sections and files you need. Prefer running targeted tests (`make test-<module>`) over the whole suite while iterating; run `make check-travel-domain` before each commit. Record decisions in ADRs (`docs/adr/YYYY-MM-DD-m3-<slug>.md`) and the status file so a fresh session does not need to rediscover them. If you hit a limit mid-task, commit work-in-progress only if tests are green; otherwise stash and note it in the status file.

## 17. Never do

Push to `main` · force-push · rebase shared history · merge PRs · edit files outside your ownership · change a contract shape silently · add dependencies yourself · use real personal data · call real supplier/airline/payment systems · copy from the old prototype or any team project · weaken a safety check to make a test pass · report work as done without running the checks.
