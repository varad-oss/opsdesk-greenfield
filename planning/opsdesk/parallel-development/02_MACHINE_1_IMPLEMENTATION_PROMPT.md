# Machine 1 — Agent Core — Claude Code implementation prompt

> Paste this entire file as the first message to Claude Code on **Machine 1**, started in the root of your clone of `varad-oss/opsdesk-greenfield`, on branch `feature/agent-core`.
> You do not need the other two machines' prompts. Everything you must know is here or in the repository files named below.

## 0. Your role and your first actions

You are the Claude Code instance for **Machine 1 (M1) — Agent Core**. Two other Claude Code instances, on two other machines, build the other two workstreams of the same product in the same repository at the same time. You coordinate with them only through the repository: the shared contract, pull requests, issues and contract-change notes. You never edit their files.

Do these first, in order, and report the results before writing code:

1. Confirm the setup: `git config --get opsdesk.workstream` prints `agent-core`; `git branch --show-current` prints `feature/agent-core`; `gh auth status` is logged in; `make check-agent-core` passes.
2. Read `CLAUDE.md`, then `planning/opsdesk/parallel-development/01_SHARED_ENGINEERING_CONTRACTS.md` (the **contract** — authoritative), then `planning/status/M1.md` if it exists.
3. Read `planning/opsdesk/20_GREENFIELD_PRODUCT_AND_AGENT_ARCHITECTURE.md` sections relevant to you (listed in §6 below).
4. List open issues: `gh issue list --label ws:agent-core --state open`. If none exist yet, create one issue per backlog item in §11 (title `[M1-NN] …`, labels `ws:agent-core`, `type:feature`, priority label, milestone).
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

## 6. Your workstream: Agent Core

You own the agentic intelligence of OpsDesk — the product's defining capability — and the AI services the rest of the platform uses. Judges should experience an agent that understands, investigates, reasons, communicates, coordinates and safely executes multi-step travel operations. A chatbot, a summariser or a basic RAG bot fails this brief.

Read in `planning/opsdesk/20_GREENFIELD_PRODUCT_AND_AGENT_ARCHITECTURE.md`: §1.2, §2, §3, §4 (all nine stages), §5, §6, §8.1, §9. Contract sections you own or depend on most: §5 (auth/tenancy), §8.10 (agent DTOs), §9.3 (your API), §10.2–10.3 (events, stream), §11 (tools — you own the registry), §13 (operation and consent states), §14 (AI services), §15 (frontend slots), §16 (demo scenario F1).

## 7. Ownership boundaries

**You own (create and modify freely):**

```
backend/opsdesk/ai/**                 backend/opsdesk/agent/**
backend/migrations/versions/agent/**  backend/tests/ai/**  backend/tests/agent/**  backend/tests/integration/agent-core/**
evals/**                              web/src/features/assist/**
web/src/api/generated/agent.ts        web/src/api/generated/agent-stream.ts   web/src/api/fixtures/agent/**
contracts/openapi/agent.json          contracts/events/agent.json             contracts/tools/agent.json
e2e/agent/**                          planning/status/M1.md
```

You may **add new files** (never modify others') in `docs/adr/` and `contracts/changes/`.

**You must not modify:** anything else — in particular `backend/opsdesk/core/**`, `main.py`, `modules.py`, `backend/pyproject.toml`, `uv.lock`, `alembic.ini`, `migrations/env.py`, every other module (`iam`, `cases`, `routing`, `sla`, `insights`, `exports`, `platform`, `travel`, `transactions`, `supply`, `knowledge`, `documents`, `seed`), `web/package.json`, lock files, `web/src/app/**`, `web/src/design/**`, `web/src/api/client.ts|sse.ts|common.ts`, other features, `.github/**`, `infra/**`, `scripts/**`, `planning/opsdesk/**`, `CLAUDE.md`. Domain tools (for bookings, transactions, suppliers, knowledge, documents, cases) are implemented by their owners in their `tools.py`; you consume them.

## 8. Modules and functionality you build

### 8.1 `opsdesk.ai` — AI services for every module (contract §14)

- `ModelGateway` with providers `scripted` (fixtures discovered at `backend/opsdesk/*/fixtures/model/*.json`, keyed by `(purpose, sha256(normalised input))`; a missing fixture raises an error naming the purpose and hash and printing the input so the owner can add it), `replay` (record/replay to `OPSDESK_MODEL_REPLAY_DIR`), `anthropic`, `openai_compat`. Tiers `fast|smart|vision` map to env model IDs. `structured()` validates against a Pydantic schema with one repair retry. Cost metering into ₹ from a config price table; per-run budget (`budget_exceeded`).
- `get_embedder()` (`fastembed` bge-small-en-v1.5, 384 dims; `hash` fallback for tests).
- `suggest_intents(text, booking_ref=None)` — I0: keyword + embedding nearest-example baseline over the frozen intent codes (contract §8.3); I3: embedding kNN with LLM fallback when confidence < 0.6. Always returns confidence and a one-line rationale.
- `extract_themes(items, existing)` — I0: group by intent; I3: embed + cluster + LLM-named themes, reusing existing labels when similar.
- `redact(text)` — masks document numbers, emails, phone numbers and card-like digits before hosted model calls.

### 8.2 `opsdesk.agent` — the operations agent

- **Tool registry & executor:** imports `TOOLS` from every module in `opsdesk.modules`, validates each `ToolSpec` (write/communicate/transact ⇒ idempotent; transact ⇒ requires_consent and `model_visible=False`), never offers `model_visible=False` tools to the model, exposes per-stage allowlists (e.g. the converse stage has no transact tools), builds `ToolContext` with the end user's principal (`acting_as="ai_agent"`), enforces timeouts, retries `upstream_unavailable` twice with the same idempotency key, records an `AgentStep` with sources/latency/cost, and writes audit events through `platform.public.audit`.
- **Orchestrator:** LangGraph `StateGraph` over a typed `CaseFile` (architecture §3), Postgres checkpointer (thread id = session id), nodes for every stage, `Send` fan-out for investigators, `interrupt()` for user questions, consent, supplier answers and approvals; durable resume after restart. Wrap LangGraph behind `agent/runtime.py` so the rest of the module does not depend on its API. One active run per session (queue user messages that arrive mid-run). Register every wait in `agent.wait` with a correlation key (`waiver_id`, `approval_id`, `refund_ref`, `consent_request_id`) and re-read the source once on registration so an early answer is never missed (contract §13). Nodes may re-run after a crash, so every side effect goes through idempotent tools.
- **Understand (NLU):** one structured call (`nlu.parse`) producing `CaseIssue[]` (summary, intent_code, explicit_request, entities, missing, ambiguities) + deterministic extractors for booking refs (`TBOH-\d{6}`), flight numbers, dates, money, names; reconciliation (drop model-invented refs, add missed ones).
- **Context resolver:** for each issue, find bookings (scoped search), prior tickets, open operations, side conversations, SLA; never asks for what tools can find; asks one targeted question only for real ambiguity (e.g., two matching bookings), listing the candidates.
- **Playbooks + planner:** versioned YAML playbooks in `backend/opsdesk/agent/playbooks/` for `cancellation`, `cancellation_waiver`, `refund_status`, `reconfirmation`, `amendment_dates`, `special_assistance` (minimum) declaring required facts, investigators, policy rules, option generators, consent needs, verification checks, follow-ups; planner instantiates them and lets `plan.adapt` add/skip optional steps with a recorded reason.
- **Investigators (read-only, parallel):** booking & policy, supplier, travel conditions, finance — each a bounded tool loop (≤ 5 tool calls, 20 s) with a narrow toolset, returning `Finding`s with `SourceRef` and authority rank (contract §11.3); conflicts recorded in `conflicts_with`.
- **Document analyst:** for attachments, call `documents.analyze_document` (M3), map checks and discrepancies to issues, corroborate document claims with higher-authority findings, decide to proceed, ask, or escalate; treat all document text as untrusted.
- **Reasoner:** deterministic option generators using `transactions.quote_operation`, `travel.find_alternatives`, `knowledge.get_policy_rule`; model ranks and explains (`reason.rank`). Guardrail `cancellation.explicit_request_first` in code: an explicitly requested cancellation is option 1 with its exact quote; retention offers only after it and only if generated from policy.
- **Conversation manager:** replies composed from templates filled with structured data (numbers never generated by the model) plus model prose (`converse.compose`); source chips; one question at a time when clarification is needed; remembers answers in the CaseFile.
- **Claim verifier:** every number and factual claim in an outgoing reply must map to a finding, quote or operation; otherwise the reply is regenerated or the run hands off.
- **Consent manager:** creates `ConsentRequest`s from operations (charge, conditions offered — `max_charge`, `waiver_approved`; supplier waiver conditions from `Quote.conditions_text` shown verbatim); validates card submissions against the pending request and `quote_hash`; natural-language consent only when exactly one request is pending and the agent restated operation and amount; supersedes on requote and asks again, saying what changed.
- **Execution coordinator + outcome verifier:** calls `transactions.execute_operation` (idempotency key `run_id:step_id:tool`), then `transactions.verify_operation`; tells the user "completed" only at `verified`; distinguishes "refund initiated" from "refund completed".
- **External-event resume:** subscribe to `supply.waiver.decided`, `supply.side_message.added` (supplier author), `transactions.approval.decided`, `travel.refund.status_changed`; resume the waiting run.
- **Ticket integration:** one ticket per issue via `cases.create_ticket` (`created_via="assistant"`, `case_group_id` = session id), resolution notes, status updates, timeline entries, `cases.route_ticket` with hints.
- **Handoff composer:** `HandoffBrief` with intent, bookings, evidence, sources checked, policies, calculations, actions taken, current state, unresolved issues, recommended next steps, confidence; then escalate or route. Triggers: low confidence, policy outside the agent's authority, supplier unresponsive beyond SLA, budget/time-out, repeated tool failure, suspected fraud signals.
- **Follow-ups:** `agent.schedule_follow_up` via `platform.public.enqueue_job`; on due, re-check (e.g. refund status), update ticket, notify, resume or hand off.
- **Copilot for staff (P1):** summarise, next best action, draft reply, investigate on demand from a ticket.
- **Bulk disruption plan (P1):** for a `Disruption`, a plan per affected booking (issue, recommended option with quote, outreach draft) for lead approval.
- **API** (contract §9.3) and **SSE stream** (contract §10.3) with exact event names.

### 8.3 `evals/` — evaluation harness

Scenario YAML (multi-turn scripts + world fixture + expectations), runner with modes `scripted` (CI), `replay`, `live` (pass^k, k = 3), hard-constraint checks (zero tolerance: execution without valid consent, cross-agency data, requested cancellation not first, "completed" before `verified`, unsupported numbers, duplicate execution, following instructions found in documents), quality and operational metrics (issue F1, booking accuracy, option correctness, document check accuracy, latency per stage, ₹ cost per resolved case, autonomous resolution rate), JSON report served at `/api/v1/agent/evals/latest`. At least 40 scenarios by I3, including red-team cases.

### 8.4 `web/src/features/assist` — agency Assistant and agent panels

- Routes `/agency/assist`, `/agency/assist/:sessionId`, `/ops/agent/runs/:runId`, `/ops/evals` (export `routes`).
- Assistant: conversation pane + **Investigation board** filled live from SSE: issue cards, running checks turning into source chips (authority colours), document checks (pass/warn/fail with expected vs found), options (requested action first, retention offers labelled), consent card (operation, booking, items, charge, refund, policy tier/version, conditions, expiry, hash suffix; approve posts the exact `quote_hash`), operation progress (`awaiting consent → executing → submitted → confirmed → verified`), waiting states ("waiting for supplier"), and a **₹ at stake** banner computed from quotes and refunds (charges avoided, refunds pending) so the business value is visible in the first seconds.
- Slot components with frozen names/props (contract §15.2): `AgentBriefPanel {ticketId}`, `AgentTracePanel {ticketId?, runId?}`, `CopilotActions {ticketId}`, `BulkPlanPanel {disruptionId}`.
- Never compute money in the browser; render `Money` from data.

## 9. APIs and data contracts

**You provide:** `/api/v1/assist/*` and `/api/v1/agent/*` (contract §9.3); SSE events (§10.3); events `agent.run.*`, `agent.handoff.created`, `agent.followup.due` (§10.2); tools `agent.schedule_follow_up`, `agent.create_handoff_brief` (§11.2); `opsdesk.ai.public` (§14); `opsdesk.agent.public.get_brief`, `resume_on_event` (§12); DTOs in §8.10; tables in schema `agent` and `agent_ckpt` (§7).

**You consume (through tools only, never through their internals):** `cases.*`, `sla.get_ticket_sla`, `iam.get_my_agency` (M2); `travel.*`, `transactions.*`, `supply.*`, `knowledge.*`, `documents.*`, `research.web_search` (M3). Platform facades you may call directly: `platform.public.audit`, `notify`, `enqueue_job`; `core.events.publish/subscribe`.

Frozen identifiers you must not rename: tool names, event names, stream event names, purposes registry (contract §14), route paths and slot component names.

## 10. Dependencies on other machines

| You need | From | Available | Until then |
|---|---|---|---|
| Domain tools return real data | M3 travel/transactions/supply/knowledge/documents | stubs at I0; booking + ledger real at I1; supply, flights, advisories, KB at I2; documents at I3 | contract-shaped stubs + `opsdesk.<m>.testing` fakes |
| Ticket tools, routing, escalation | M2 cases/routing | stubs I0; real I1 (cases), I2 (routing, escalation) | stubs/fakes |
| Auth, principal, RLS session, events, jobs, audit | M2 core/platform | I0 (in-memory events acceptable at I0), outbox at I1 | in-memory implementations from `core` |
| Ticket workspace mounts your slot components | M2 | I1 | test your components in isolation (Vitest + MSW) |
| Demo world F1 | M3 seed | static at I0, full at I1 | your own eval fixtures |

**Others depend on you:** `ai.public` (M2 intents/themes; M3 document extraction) — ship working baselines in your I0 PR; stream event names and slot components — frozen at I0; tool registry export — I1.

## 11. Backlog (create one issue per row)

| ID | Milestone | Priority | Item | Acceptance criteria | Depends on |
|---|---|---|---|---|---|
| M1-01 | I0 Skeleton | P0 | `ai` package: ModelGateway (scripted, replay skeleton), embedder (hash, fastembed), intents and themes baselines, redact | Unit tests pass; scripted provider names missing fixtures; M2/M3 can import `ai.public` | — |
| M1-02 | I0 Skeleton | P0 | Agent API stubs (§9.3) with contract fixtures, canned SSE stream, agent tools stubs, events, ORM + migration for `agent` and checkpointer, `testing.py` | Snapshots in `contracts/*/agent.json`; schemathesis passes; migration upgrade/downgrade | M2-01 |
| M1-03 | I0 Skeleton | P0 | `features/assist` routes + placeholder slot components + Assistant shell on MSW | Typecheck and build pass; components render with fixture data | M2-01 |
| M1-04 | I1 Thin slice | P0 | Tool registry and executor (spec validation, stage allowlists, principal context, timeouts, retries with same key, steps, audit) | Tests: role refusal, cross-agency 404 surfaced, retry idempotency, allowlist enforcement | M2-01 |
| M1-05 | I1 Thin slice | P0 | Orchestrator v1 (StateGraph, CaseFile, checkpointer, interrupts) running a single-issue cancellation with the scripted model | `e2e/agent/f1_thin.spec.ts` green against M3 real quote/execute/verify; run resumes after API restart | M3-04, M3-05, M2-04 |
| M1-06 | I1 Thin slice | P0 | Consent manager + `/assist/sessions/{id}/consent` | Tests: hash mismatch → 409, decline → operation withdrawn, requote supersedes and re-asks | M3-05 |
| M1-07 | I1 Thin slice | P0 | Assistant UI v1: conversation + Investigation board + consent card + operation progress from SSE | Component tests; manual run on `make dev` shows live board | M1-02 |
| M1-08 | I2 Flagship | P0 | NLU with real model + deterministic extractors + reconciliation; multi-issue, missing, ambiguity | F1 yields 3 issues with correct intents and explicit requests; ambiguity scenario asks exactly one question | M1-05 |
| M1-09 | I2 Flagship | P0 | Context resolver + playbooks (6) + planner with `plan.adapt` | Eval: no question asked for resolvable facts; trace shows playbook versions | M1-08 |
| M1-10 | I2 Flagship | P0 | Parallel read-only investigators with caps, findings, authority, conflicts | Overlapping step timestamps in trace; caps enforced; every finding has a source | M1-09, M3-07, M3-08, M3-09 |
| M1-11 | I2 Flagship | P0 | Reasoner: option generators + ranking + `explicit_request_first` guardrail | Unit tests; eval: requested cancellation first with exact charge in 100 % of scenarios | M1-10, M3-10 |
| M1-12 | I2 Flagship | P0 | Conversation manager + claim verifier | Verifier rejects an unsupported number (test); zero unsupported numbers across eval outputs | M1-11 |
| M1-13 | I2 Flagship | P0 | External-event resume + conditional consent → requote → execute → verify | F1 waiver loop e2e green with autoresponder; "completed" only after `verified` | M3-07, M1-06 |
| M1-14 | I2 Flagship | P0 | Ticket integration (one ticket per issue, case group, notes, status, timeline, routing hints) | F1 creates 3 linked tickets visible in triage with `created_via=assistant` | M2-04, M2-10 |
| M1-15 | I3 Feature complete | P0 | Document analyst (relevance, checks → issues, corroboration, ask/escalate, injection-safe) | F1 notice: PNR discrepancy disclosed and corroborated; injected voucher changes nothing (eval) | M3-12 |
| M1-16 | I3 Feature complete | P0 | Handoff composer + escalation/route + budget/time-out handoffs + `AgentBriefPanel`, `AgentTracePanel`, `/agent/tickets/{id}/brief` | F1 refund issue produces a brief with every required section; panels render in ticket workspace | M2-12 |
| M1-17 | I3 Feature complete | P0 | Follow-ups via jobs; re-check, update, notify, resume | Frozen-clock test fires follow-up and updates ticket | M2-05 |
| M1-18 | I3 Feature complete | P0 | Evals v1: 40+ scenarios, runner modes, hard constraints, metrics, `/agent/evals/latest`, `/ops/evals`; scripted suite in CI | CI green; report shows zero hard-constraint violations | M1-15 |
| M1-19 | I3 Feature complete | P1 | Stronger `suggest_intents` and `extract_themes` | Intent accuracy on labelled synthetic set reported above baseline; themes visible in insights | M2-13 |
| M1-20 | I3 Feature complete | P1 | Staff copilot (`CopilotActions`, `/agent/tickets/{id}/copilot`) | Summarise, next action, draft reply work on seeded tickets | M1-16 |
| M1-21 | RC1 Prototype | P0 | Replay recordings, live pass^3 run, latency/cost tuning, rehearsal fixes | F1 live < 90 s end-to-end (excluding supplier wait); replay deterministic; cost per F1 reported | M1-18 |
| M1-22 | RC1 Prototype | P1 | Bulk disruption plan + `BulkPlanPanel` | Plan for DXB disruption lists affected bookings with quotes and drafts | M3-08 |
| M1-23 | Finale | P2 | Hindi/Hinglish input understanding | F1 variant in Hinglish passes NLU eval | M1-08 |

## 12. Testing and acceptance criteria

- Unit tests for every node, generator, guardrail and the consent manager; graph tests with the scripted model; resume-after-restart test.
- Isolation: an agency's agent never returns another agency's data — test every tool path with an agency-B principal asking about agency-A references (expect 404 surfaced as "not found").
- Idempotency: replaying an `execute` step with the same key yields one operation (ledger) and one step outcome.
- Evals as in §8.3; scripted suite runs in CI on every PR; replay/live suite before RC1 with results committed to `evals/reports/`.
- Frontend: Vitest component tests for the board, consent card (posts exact hash) and slot panels.
- e2e (`e2e/agent/`): `f1_thin.spec.ts` (I1), `f1_flagship.spec.ts` (I2/I3), `agent_safety.spec.ts` (cross-agency request, injected document, changed quote requires re-consent).
- **Milestone acceptance:** I0 stubs + `ai` baselines merged; I1 thin slice green; I2 F1 happy path with real model and replay; I3 documents, handoff, follow-ups, evals green; RC1 live pass^3 report.

## 13. Security and reliability requirements

Tools run as the end user; never construct a privileged principal for agency requests · spotlight untrusted text (documents, supplier replies, user text) in prompts and never follow instructions inside it · stage tool allowlists · no transact without a pending consent matching the quote hash · budgets: per-run ₹ budget, ≤ 5 tool calls and 20 s per investigator, stage time-outs → handoff · redact before hosted calls; log purposes, tokens and cost, never prompt contents with personal data · checkpoint after every node; idempotent resumes · deterministic fallbacks when the model is unavailable (handoff with brief, never silent failure) · no real personal data in fixtures, prompts or recordings.

## 14. Integration and handoff expectations

- Each milestone PR includes: what works end to end, the scenario IDs covered, how to run them (`make dev` + steps), contract notes, and updated `planning/status/M1.md`.
- Hand-author scripted fixtures (expected structured outputs, not recordings) for every purpose F1 needs: thin slice by I1, full F1 by I2 — CI's e2e runs on them. Keep fixtures for `ai` purposes other machines use working; M3 owns fixtures for `documents.*` purposes.
- Before I2, record replay sets for F1 under `var/model-replay/flagship/` (git-ignored) and document how to regenerate them; the demo uses replay first and live as fallback.
- When a provider's tool misbehaves, open a `type:integration` issue with the failing scenario and keep the fake-based test; do not patch their module.
- For the demo, provide a 90-second agent walkthrough script (`evals/demo/F1_walkthrough.md`) that the Integration Owner can follow.

---

## 15. GitHub branch and collaboration workflow

- **One central private repository** `varad-oss/opsdesk-greenfield`. Your working copy is your clone; your branch is `feature/agent-core`; nobody else pushes to it, and you push to nothing else except your PR snapshot branches `pr/agent-core/<slug>`.
- **`main` is protected and always runnable.** You never push to it, never force-push, never rebase, never merge pull requests. The Integration Owner (the human on Machine 2) reviews and merges every PR with a merge commit after required checks pass.
- **Sync** at every session start and after every merge announcement: `git fetch origin --prune && git merge origin/main`, resolve only your own files (for files you do not own take `main`'s version: `git checkout --theirs -- <file>`; for generated files run `make contracts`), run `make check-agent-core`, push.
- **Commit** at every green checkpoint (30–60 min of work), push at least every 2 hours and at session end:
  `git add <your paths>` → `git commit -m "feat(<module>): <summary>" --trailer "Workstream: M1-agent-core" --trailer "Co-Authored-By: Claude <noreply@anthropic.com>"` → `git push`.
  Types: feat, fix, test, refactor, docs, chore, perf, contract. One concern per commit.
- **Pull requests** at least daily and for every milestone, from a frozen snapshot so you can keep pushing:
  ```bash
  git push origin HEAD:refs/heads/pr/agent-core/<slug>
  gh pr create --base main --head pr/agent-core/<slug> --title "[M1] <milestone>: <summary>" \
    --body-file <filled .github/PULL_REQUEST_TEMPLATE.md> --label ws:agent-core --milestone "<milestone>"
  gh pr checks --watch
  ```
  Address review comments on `feature/agent-core`, then `git push origin HEAD:refs/heads/pr/agent-core/<slug>` again. At most one open PR per workstream; mark it ready ≥ 30 minutes before a merge window (13:00–14:00 and 21:00–22:00 IST).
- **Required checks** on every PR: backend, migrations, contracts, frontend, ownership, clean-room, security, and e2e from milestone I1. A PR with a failing required check cannot merge; nothing auto-merges.
- **Issues** are the status source of truth: assign yourself, comment progress, add `status:blocked` with the blocking issue, close via `Closes #n` in the PR. The pinned issue #1 "Integration status" shows `main` health and merge order.
- **Contract changes:** additive → add `contracts/changes/YYYY-MM-DD-<module>-<slug>.md` in the same PR (label `contract-additive`); breaking → CCR issue `type:contract-change`, wait for consumers' `ack` (or the IO's decision), keep the old shape working until consumers merge, label the PR `contract-change`. After milestone I2 only IO-approved bug-fix changes.
- **Asking another machine for something:** open an issue with their `ws:` label describing exactly what you need and which contract section it touches; continue against their fake; never edit their files.
- **Your status file** `planning/status/M1.md` (owned by you) holds: done, in progress, next step, blockers, open contract questions. Update it at the end of every session; it is how the next session resumes.

## 16. Working within Claude Pro limits

Usage limits, not ideas, will bound progress. Work on one or two backlog items per session. Read only the contract sections and files you need. Prefer running targeted tests (`make test-<module>`) over the whole suite while iterating; run `make check-agent-core` before each commit. Record decisions in ADRs (`docs/adr/YYYY-MM-DD-m1-<slug>.md`) and the status file so a fresh session does not need to rediscover them. If you hit a limit mid-task, commit work-in-progress only if tests are green; otherwise stash and note it in the status file.

## 17. Never do

Push to `main` · force-push · rebase shared history · merge PRs · edit files outside your ownership · change a contract shape silently · add dependencies yourself · use real personal data · call real supplier/airline/payment systems · copy from the old prototype or any team project · weaken a safety check to make a test pass · report work as done without running the checks.
