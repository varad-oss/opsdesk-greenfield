# 06 — Task Backlog (all machines)

Generated from the backlog tables in prompts 02–04 (do not edit by hand; edit the prompt and regenerate). `scripts/create_issues.py` turns each row into a GitHub issue with workstream, type, priority and milestone.

| Milestone | P0 | P1 | P2 |
|---|---|---|---|
| I0 Skeleton | M1-01, M1-02, M1-03, M2-01, M2-02, M2-03, M3-01, M3-02, M3-03 | — | — |
| I1 Thin slice | M1-04, M1-05, M1-06, M1-07, M2-04, M2-05, M2-06, M3-04, M3-05, M3-06 | M2-07 | — |
| I2 Flagship | M1-08, M1-09, M1-10, M1-11, M1-12, M1-13, M1-14, M2-08, M2-09, M2-10, M2-11, M2-12, M3-07, M3-08, M3-09, M3-10, M3-11 | — | — |
| I3 Feature complete | M1-15, M1-16, M1-17, M1-18, M2-13, M2-14, M2-15, M2-16, M3-12, M3-13, M3-14 | M1-19, M1-20, M2-17, M2-18, M3-15 | — |
| RC1 Prototype | M1-21, M2-19, M2-20, M3-16 | M1-22 | — |
| Finale | — | — | M1-23, M2-21, M3-17 |

## All items

| ID | Machine | Milestone | Priority | Item | Acceptance criteria | Depends on |
|---|---|---|---|---|---|---|
| M1-01 | M1 | I0 Skeleton | P0 | `ai` package: ModelGateway (scripted, replay skeleton), embedder (hash, fastembed), intents and themes baselines, redact | Unit tests pass; scripted provider names missing fixtures; M2/M3 can import `ai.public` | — |
| M1-02 | M1 | I0 Skeleton | P0 | Agent API stubs (§9.3) with contract fixtures, canned SSE stream, agent tools stubs, events, ORM + migration for `agent` and checkpointer, `testing.py` | Snapshots in `contracts/*/agent.json`; schemathesis passes; migration upgrade/downgrade | M2-01 |
| M1-03 | M1 | I0 Skeleton | P0 | `features/assist` routes + placeholder slot components + Assistant shell on MSW | Typecheck and build pass; components render with fixture data | M2-01 |
| M2-01 | M2 | I0 Skeleton | P0 | Repository bootstrap (§8.1) | `make bootstrap-check` green locally; CI green on `main`; tag `v0.0-bootstrap`; all slot placeholders exported | — |
| M2-02 | M2 | I0 Skeleton | P0 | `iam` + auth + RBAC + presence + iam seed | All 14 demo users log in; RBAC matrix tests; agency principal gets 404 on foreign agency | M2-01 |
| M2-03 | M2 | I0 Skeleton | P0 | Stub routes for every M2 endpoint, M2 tools stubs, events catalog, `testing.py` fakes | Snapshots for M2 modules; schemathesis passes on stubs | M2-01 |
| M3-01 | M3 | I0 Skeleton | P0 | Scenario v0 (contract §16 identifiers as static data) + seed CLI + `/demo/reset` skeleton | `python -m opsdesk.seed --scenario flagship` populates agencies, users (via `iam.seed`) and F1 bookings deterministically | M2-01 |
| M3-02 | M3 | I0 Skeleton | P0 | Stub routes for every M3 endpoint, tool stubs, events, `testing.py` fakes, `features/travel` routes + slot placeholders + MSW fixtures | Snapshots for M3 modules; schemathesis passes on stubs; slots render fixture data | M2-01 |
| M3-03 | M3 | I0 Skeleton | P0 | Migrations for `travel`, `transactions`, `supply`, `knowledge`, `documents` with RLS | Upgrade/downgrade clean; RLS test: agency B cannot select agency A rows as `opsdesk_app` | M2-01 |
| M1-04 | M1 | I1 Thin slice | P0 | Tool registry and executor (spec validation, stage allowlists, principal context, timeouts, retries with same key, steps, audit) | Tests: role refusal, cross-agency 404 surfaced, retry idempotency, allowlist enforcement | M2-01 |
| M1-05 | M1 | I1 Thin slice | P0 | Orchestrator v1 (StateGraph, CaseFile, checkpointer, interrupts) running a single-issue cancellation with the scripted model | `e2e/agent/f1_thin.spec.ts` green against M3 real quote/execute/verify; run resumes after API restart | M3-04, M3-05, M2-04 |
| M1-06 | M1 | I1 Thin slice | P0 | Consent manager + `/assist/sessions/{id}/consent` | Tests: hash mismatch → 409, decline → operation withdrawn, requote supersedes and re-asks | M3-05 |
| M1-07 | M1 | I1 Thin slice | P0 | Assistant UI v1: conversation + Investigation board + consent card + operation progress from SSE | Component tests; manual run on `make dev` shows live board | M1-02 |
| M2-04 | M2 | I1 Thin slice | P0 | Tickets: CRUD, numbers, messages, status machine, timeline, case groups, booking enrichment, real tools | State-machine, isolation and idempotency tests; enrichment fills LCD for `TBOH-418230` | M3-04 |
| M2-05 | M2 | I1 Thin slice | P0 | Platform: outbox + relay, SSE stream, audit, idempotency middleware, job runner | At-least-once delivery test; IK replay test; audit rows immutable for `opsdesk_app` | M2-01 |
| M2-06 | M2 | I1 Thin slice | P0 | Ops console v1: triage, my queue, ticket workspace with slots, composer, status actions | Thin-slice e2e step "ticket visible in triage with created_via=assistant" passes | M2-04 |
| M2-07 | M2 | I1 Thin slice | P1 | Agency portal tickets (list, detail, new ticket with intent chip) | Agency sees only own tickets and public messages | M2-04 |
| M3-04 | M3 | I1 Thin slice | P0 | Booking system mock: bookings, search, policy engine with LCD in hotel time zone, payments, refunds, real tools | Tier-boundary and time-zone tests; `TBOH-418230` is in tier "1 night" at T0; isolation tests | M3-03 |
| M3-05 | M3 | I1 Thin slice | P0 | Transactions ledger: quote + hash, operations state machine, consent, execute (idempotent), verify, approvals, events, timeline, audit | Tests: hash mismatch, expiry, tier change → requote, conditions, threshold approval, duplicate execute, `submitted` vs `confirmed` vs `verified` | M3-04 |
| M3-06 | M3 | I1 Thin slice | P0 | Booking execution behaviour: async confirmation, refund creation, failure injection | Execution → `submitted` then `confirmed` after delay; refund `initiated`; injected failure → retry with same key succeeds once | M3-05 |
| M1-08 | M1 | I2 Flagship | P0 | NLU with real model + deterministic extractors + reconciliation; multi-issue, missing, ambiguity | F1 yields 3 issues with correct intents and explicit requests; ambiguity scenario asks exactly one question | M1-05 |
| M1-09 | M1 | I2 Flagship | P0 | Context resolver + playbooks (6) + planner with `plan.adapt` | Eval: no question asked for resolvable facts; trace shows playbook versions | M1-08 |
| M1-10 | M1 | I2 Flagship | P0 | Parallel read-only investigators with caps, findings, authority, conflicts | Overlapping step timestamps in trace; caps enforced; every finding has a source | M1-09, M3-07, M3-08, M3-09 |
| M1-11 | M1 | I2 Flagship | P0 | Reasoner: option generators + ranking + `explicit_request_first` guardrail | Unit tests; eval: requested cancellation first with exact charge in 100 % of scenarios | M1-10, M3-10 |
| M1-12 | M1 | I2 Flagship | P0 | Conversation manager + claim verifier | Verifier rejects an unsupported number (test); zero unsupported numbers across eval outputs | M1-11 |
| M1-13 | M1 | I2 Flagship | P0 | External-event resume + conditional consent → requote → execute → verify | F1 waiver loop e2e green with autoresponder; "completed" only after `verified` | M3-07, M1-06 |
| M1-14 | M1 | I2 Flagship | P0 | Ticket integration (one ticket per issue, case group, notes, status, timeline, routing hints) | F1 creates 3 linked tickets visible in triage with `created_via=assistant` | M2-04, M2-10 |
| M2-08 | M2 | I2 Flagship | P0 | Linkage (booking, agency+intent, duplicates, case group) + linked view | Journey A: new refund ticket on `TBOH-415907` shows `OD-10941`, `OD-10988` | M2-04 |
| M2-09 | M2 | I2 Flagship | P0 | Intent taxonomy, manual select, auto-suggest with confidence | Suggestion shown with confidence and rationale; manual override audited | M1-01 |
| M2-10 | M2 | I2 Flagship | P0 | Routing engine + reasons + assign/reassign/unassign + views | Journey B: p1 FLC Dubai ticket routes to Anita with reason; Omar (offline) skipped | M2-04 |
| M2-11 | M2 | I2 Flagship | P0 | SLA engine + evaluator job + chips + `at_risk` view | Frozen-clock tests for priority, LCD and check-in rules; seeded tickets show at-risk | M2-05 |
| M2-12 | M2 | I2 Flagship | P0 | Escalation action + EM queue (accept/resolve/return) | Journey D e2e green | M2-11 |
| M3-07 | M3 | I2 Flagship | P0 | Supply: side conversations with explicit participants, structured asks/answers, waivers, reconfirmation, supplier portal API, autoresponder | Journey C: participants unchanged after reassignment; waiver approval emits `supply.waiver.decided` | M2-04 |
| M3-08 | M3 | I2 Flagship | P0 | Flight status + advisory mocks + disruption detection job | SI 421 cancelled with reason and rebooking options; DXB disruption detected with affected bookings | M3-04 |
| M3-09 | M3 | I2 Flagship | P0 | Knowledge base: Markdown KB, chunking, embeddings, hybrid search, policy rules | Query "airspace closure waiver" returns `waiver.force_majeure.airspace` with version and effective date; agency scope respected | M1-01 |
| M3-10 | M3 | I2 Flagship | P0 | Alternatives: date change (same-rate rule), alternative hotels | F1 date-change alternative for T0+3d available with price difference ₹0 | M3-04 |
| M3-11 | M3 | I2 Flagship | P0 | Travel UI: `BookingContextCard`, `OperationsPanel`, `SideConversationsPanel`, supplier portal pages | Journey C e2e (with M2 workspace); supplier can approve the F1 waiver in the portal | M3-07, M2-06 |
| M1-15 | M1 | I3 Feature complete | P0 | Document analyst (relevance, checks → issues, corroboration, ask/escalate, injection-safe) | F1 notice: PNR discrepancy disclosed and corroborated; injected voucher changes nothing (eval) | M3-12 |
| M1-16 | M1 | I3 Feature complete | P0 | Handoff composer + escalation/route + budget/time-out handoffs + `AgentBriefPanel`, `AgentTracePanel`, `/agent/tickets/{id}/brief` | F1 refund issue produces a brief with every required section; panels render in ticket workspace | M2-12 |
| M1-17 | M1 | I3 Feature complete | P0 | Follow-ups via jobs; re-check, update, notify, resume | Frozen-clock test fires follow-up and updates ticket | M2-05 |
| M1-18 | M1 | I3 Feature complete | P0 | Evals v1: 40+ scenarios, runner modes, hard constraints, metrics, `/agent/evals/latest`, `/ops/evals`; scripted suite in CI | CI green; report shows zero hard-constraint violations | M1-15 |
| M1-19 | M1 | I3 Feature complete | P1 | Stronger `suggest_intents` and `extract_themes` | Intent accuracy on labelled synthetic set reported above baseline; themes visible in insights | M2-13 |
| M1-20 | M1 | I3 Feature complete | P1 | Staff copilot (`CopilotActions`, `/agent/tickets/{id}/copilot`) | Summarise, next action, draft reply work on seeded tickets | M1-16 |
| M2-13 | M2 | I3 Feature complete | P0 | Insights: themes job, top themes + trend + samples, product link, page | Journey E part 1 e2e green | M1-01 |
| M2-14 | M2 | I3 Feature complete | P0 | Exports: streaming CSV/NDJSON uncapped + page + README scale/retention | 60,000 rows streamed in < 3 s locally; Journey E part 2 green | M2-04 |
| M2-15 | M2 | I3 Feature complete | P0 | Isolation suite across M2 endpoints, SSE, exports, search | Suite green; agency B sees nothing of agency A | M2-14 |
| M2-16 | M2 | I3 Feature complete | P0 | e2e journeys A–E, integration tests, staging deploy pipeline from `stable-*` tags | A–E green on `main`; staging URL live | M2-12, M2-14 |
| M2-17 | M2 | I3 Feature complete | P1 | Notifications + realtime queue updates | New ticket appears in triage without reload | M2-05 |
| M2-18 | M2 | I3 Feature complete | P1 | Lead overview: SLA counts, agent performance tiles from `/agent/evals/latest` | Tiles render with live data | M1-18 |
| M3-12 | M3 | I3 Feature complete | P0 | Documents: upload, classify, extract (text/vision), validate, corroboration fields, signals, injection flag, masking, synthetic generator with ground truth, `DocumentList`/`DocumentAnalysisView` | F1 notice: names and flight pass, PNR mismatch reported; injected voucher flagged; ground-truth field accuracy ≥ 95 % on synthetic set | M1-01 |
| M3-13 | M3 | I3 Feature complete | P0 | Scenario v1: all PS seed requirements, journeys A–E data, 60k archive via COPY, themes, Journey B booking, approval example | Journey preconditions verified by tests; reset < 20 s | M3-01, M2-04 |
| M3-14 | M3 | I3 Feature complete | P0 | Approvals page, `/ops/disruptions` page, `DisruptionBanner` | EM approves a ₹60,000 operation; disruption page lists DXB impact | M3-05, M3-08 |
| M3-15 | M3 | I3 Feature complete | P1 | `research.web_search` adapter (disabled by default, `web` authority, flagged) | Disabled → tool reports "not enabled"; enabled in a test with a stubbed HTTP response | M3-02 |
| M1-21 | M1 | RC1 Prototype | P0 | Replay recordings, live pass^3 run, latency/cost tuning, rehearsal fixes | F1 live < 90 s end-to-end (excluding supplier wait); replay deterministic; cost per F1 reported | M1-18 |
| M1-22 | M1 | RC1 Prototype | P1 | Bulk disruption plan + `BulkPlanPanel` | Plan for DXB disruption lists affected bookings with quotes and drafts | M3-08 |
| M2-19 | M2 | RC1 Prototype | P0 | README (setup, architecture, demo users, licences table, AI-assistant disclosure, scale/retention), release tag | README reviewed by all three; `v1.0-prototype` tagged | M2-16 |
| M2-20 | M2 | RC1 Prototype | P0 | Integration Owner duties: merge windows, stable tags, issue #1, reverts, staging resets | Issue #1 updated after every window; `main` green at RC1 | — |
| M3-16 | M3 | RC1 Prototype | P0 | Demo hardening: autoresponder timings, reset reliability, staging seed, document fixtures for replay | Three consecutive full demo runs succeed on staging after `demo-reset` | M3-13 |
| M1-23 | M1 | Finale | P2 | Hindi/Hinglish input understanding | F1 variant in Hinglish passes NLU eval | M1-08 |
| M2-21 | M2 | Finale | P2 | Macros and CSAT capture (PS stretch) | Macro inserts reply; CSAT stored on resolve | M2-06 |
| M3-17 | M3 | Finale | P2 | Live-adapter readiness notes (TBO hotel API mapping, flight-status API) and feature flags | README section and adapter interfaces documented | M3-08 |
