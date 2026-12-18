# 21 — Three-Machine Parallel Development Plan

**Inputs:** `20_GREENFIELD_PRODUCT_AND_AGENT_ARCHITECTURE.md` (what to build), `parallel-development/01_SHARED_ENGINEERING_CONTRACTS.md` (interfaces, frozen before any machine starts), `parallel-development/00_PARALLEL_DEVELOPMENT_COORDINATION.md` (process), `05_GITHUB_SETUP_AND_COMMANDS.md` (commands), prompts `02`–`04` (what each machine does), `06_TASK_BACKLOG.md` (61 items).

---

## 1. Summary

| Machine | Workstream | Owns | Branch | Est. build effort |
|---|---|---|---|---|
| M1 | **Agent Core** | the operations agent (orchestrator, specialists, consent, verification, handoff, follow-ups), AI services, evals, agency Assistant UI and agent panels | `feature/agent-core` | ≈ 68 h |
| M2 | **Ops Platform** + Integration Owner | bootstrap and shared files, core, identity, tickets, linkage, intents, routing, SLA, escalation, insights, exports, events/audit/jobs, app shell, design system, ops console, journeys A–E, CI, staging | `feature/ops-platform` | ≈ 58 h build + ≈ 16 h integration |
| M3 | **Travel Domain** | booking system mock and policy engine, Transactions ledger, suppliers + side conversations + supplier portal, flight status, advisories, disruptions, knowledge base, document intelligence, demo world | `feature/travel-domain` | ≈ 66 h |

Eight working days (16–23 Dec) with two to three Claude Pro sessions per machine per day give roughly 70–80 productive hours per machine; the plan uses ≈ 66–74 h each and keeps P1/P2 items as the buffer.

---

## 2. How the split was chosen

The brief asked us to decide the division from first principles, not by removing one machine from the earlier four-way plan. Candidates evaluated:

| Option | Description | Strength | Fatal weakness |
|---|---|---|---|
| By layer | M1 frontend, M2 backend, M3 AI | familiar | every feature needs all three machines at once; constant cross-machine waits; the agent's tools live in someone else's code |
| By journey | each machine builds whole journeys end to end | demo-oriented | all three touch tickets, ledger and UI shell at the same time → conflicts in the most critical files |
| Four-way minus one | earlier plan with one workstream deleted and its work spread | quick | arbitrary boundaries, agent buried inside a platform stream |
| **By domain with a first-class agent (chosen)** | intelligence / operations platform / travel world + safety core | each machine owns cohesive modules with its own schemas, APIs, tools and UI panels; dependencies flow through frozen contracts | needs contract-first discipline and fakes (provided) |

Decision criteria and how the chosen split meets them:

- **Clear ownership:** every directory has one owner (contract §1); shared files have one owner (M2).
- **Cohesion:** the agent and the AI services sit together (M1); everything about tickets and operations work sits together (M2); everything that represents the outside travel world, and the ledger that changes it, sits together (M3).
- **Dependency structure:** M1 depends on M2/M3 only through tools and `core`; M2 depends on M3 only for booking enrichment and on M1 only for AI suggestions with fallbacks; M3 depends on M2's `core` and two `cases` facade calls. No cycle requires simultaneous changes.
- **Parallel feasibility:** contract-shaped stubs at I0, provider fakes, MSW fixtures and the scripted model let each machine build and test alone from day one.
- **Shared-interface complexity:** the widest interface (tools) is typed, generated into `contracts/tools/*.json`, and owned per module.
- **Effort balance:** §3.
- **Integration responsibility:** given to M2 because M2 owns the shared files and the journeys; M2's feature scope was reduced to pay for it (side conversations, supplier portal and documents moved to M3; intent and theme intelligence moved to M1).
- **Agentic complexity:** M1 is a full workstream devoted to the agent; M3 owns the deterministic safety core the agent relies on, so neither the agent nor the platform can bypass consent.

---

## 3. Workload balance

| Area | M1 Agent Core (h) | M2 Ops Platform (h) | M3 Travel Domain (h) |
|---|---|---|---|
| Bootstrap, CI, shared files | — | 6 | — |
| Stubs, fakes, migrations (I0) | 5 | 5 | 6 |
| Core domain logic | AI services 6 · orchestrator + state 8 · NLU 4 · context + playbooks + planner 6 · investigators 7 · reasoner 4 · conversation + verifier 5 · consent 4 · execution/verify/resume 4 · handoff + follow-ups 5 | iam/auth 4 · tickets/timeline/linkage/intents 10 · routing 4 · SLA + escalation 6 · platform (outbox, SSE, audit, jobs, idempotency) 6 · insights + exports 6 | booking mock + policy engine 9 · ledger 9 · supply + autoresponder 6 · flights/advisories/disruptions 5 · knowledge 5 · documents 9 · alternatives 2 · scenario + seed 7 |
| Frontend | Assistant + board + consent 8 · panels 3 | shell + design + client 5 · ops console 9 · agency tickets 2 | travel panels 5 · supplier portal 3 · approvals/disruptions 2 |
| Evaluation / e2e | evals 7 · e2e agent 2 | journeys A–E 4 | e2e travel 2 |
| Integration Owner duties | — | ≈ 16 (D0–D8) | — |
| **Total** | **≈ 68** | **≈ 74** | **≈ 66** |

The heaviest risk (agent quality) sits on M1, the heaviest coordination load on M2, the most code paths on M3. P1/P2 items (copilot, bulk plan, stronger intents, notifications, web research, macros/CSAT) are the overflow valve.

---

## 4. Ownership

Authoritative map: contract §1 (directories), §2 (shared files), §7 (database schemas), §11.2 (tools), §15 (frontend routes and slots), §16 (demo data content vs persistence). Machine-readable: `ownership.yaml` + `.github/CODEOWNERS`. Enforced by: CI `ownership` job, pre-push hook, Claude Code deny rules, review.

---

## 5. Dependencies and critical path

```mermaid
flowchart LR
  B[M2-01 Bootstrap D0 am] --> S1[M1 stubs + ai baselines]
  B --> S2[M2 auth + stubs]
  B --> S3[M3 stubs + migrations + scenario v0]
  S1 & S2 & S3 --> I0((I0 Contract Freeze v1 · D0 20:00))
  I0 --> L[M3 booking + policy + ledger]
  I0 --> T[M2 tickets + platform]
  I0 --> G[M1 registry + orchestrator + consent]
  L & T & G --> I1((I1 Thin slice · D1 22:00))
  I1 --> SUP[M3 supply + flights + advisories + KB + alternatives]
  I1 --> RT[M2 linkage + intents + routing + SLA + escalation]
  I1 --> AG[M1 NLU + playbooks + investigators + reasoner + resume]
  SUP & RT & AG --> I2((I2 Flagship + Freeze v2 · D3 22:00))
  I2 --> DOC[M3 documents + scenario v1]
  I2 --> INS[M2 insights + exports + isolation + journeys]
  I2 --> HO[M1 document analyst + handoff + follow-ups + evals]
  DOC & INS & HO --> I3((I3 Feature complete · D5 22:00))
  I3 --> RC((RC1 · D7 18:00)) --> SUB((Submit · D8))
```

**Critical path:** bootstrap → contract stubs (I0) → ledger + booking (M3) and orchestrator (M1) → thin slice (I1) → supplier loop + investigators (I2) → documents + handoff (I3) → replay recordings + demo (RC1). Any slip on M3-04/M3-05 or M1-05 moves I1; the mitigation is that M1 keeps building against M3's fakes and M2 against `FakeTravel`, so only the integration demo moves, not the work.

---

## 6. Bootstrap specification (D0)

M2 creates the skeleton described in `03_MACHINE_2_IMPLEMENTATION_PROMPT.md` §8.1: planning pack and GitHub templates installed; backend with `core`, all fifteen module packages as stubs (`public`, `api`, `tools`, `events`, `seed`, `jobs`, `models`, README), `main.py`/`modules.py` that never need edits, contracts exporter, Alembic with one branch per owner directory, docker-compose with pgvector, frontend shell with router aggregation, layouts, auth, design kit, API client, SSE helper, MSW and **placeholder slot components for M1 and M3**, Playwright smoke, Makefile and scripts. Target: ≤ 2.5 h; done when `make bootstrap-check` and CI on `main` are green and tag `v0.0-bootstrap` exists. M1 and M3 use the morning for machine setup, contract reading, ADR drafts, scripted fixtures and synthetic-document specs.

---

## 7. Integration strategy

1. **Contract first:** every API, DTO, event, tool and slot is fixed before code (contract v1.0), then realised as stubs on D0 (I0 freeze).
2. **Provider fakes and fixtures** let consumers build without waiting (`00` §7).
3. **Small, frequent PRs** from snapshot branches, two merge windows per day, provider-before-consumer merge order (`00` §5, §8).
4. **Integration milestones every 1–2 days** (I0–I3), each with a named e2e suite that must be green on `main`.
5. **CI gates** on every PR, e2e required from I1; `stable-*` tags after each green window; revert-first recovery (`00` §10).
6. **One demo world** (M3 scenario, contract §16) used by every test, so all machines talk about the same bookings and tickets.

---

## 8. Milestones and calendar (IST)

| Day | Date | M1 Agent Core | M2 Ops Platform / IO | M3 Travel Domain | Integration gate |
|---|---|---|---|---|---|
| D0 | Tue 16 Dec | setup; `ai` baselines; agent stubs; Assistant shell | **bootstrap**; auth; stubs; protection; issues | stubs; migrations; scenario v0 | **I0** 20:00 — skeleton + Contract Freeze v1 |
| D1 | Wed 17 Dec | registry; orchestrator v1; consent; board v1 | tickets; outbox/SSE/audit/jobs; console v1 | booking mock + policy engine; ledger; execution behaviour | **I1** 22:00 — thin slice e2e |
| D2 | Thu 18 Dec | NLU; playbooks; planner; investigators | linkage; intents; routing | supply + autoresponder; flights/advisories; KB | — |
| D3 | Fri 19 Dec | reasoner; conversation + verifier; resume; ticket integration | SLA; escalation; journeys A, B, D | alternatives; travel UI; supplier portal | **I2** 22:00 — flagship happy path (real model + replay), Freeze v2 |
| D4 | Sat 20 Dec | document analyst; handoff; follow-ups | insights; exports | documents pipeline + generator | — |
| D5 | Sun 21 Dec | evals v1 (CI); copilot (P1) | isolation suite; journeys A–E; staging | scenario v1 (archive, all seeds); approvals/disruptions UI | **I3** 22:00 — feature complete, feature freeze |
| D6 | Mon 22 Dec | live pass^3; latency/cost tuning; replay sets | bug bash lead; staging resets; README draft | demo hardening; 3 staging runs | stabilisation |
| D7 | Tue 23 Dec | demo walkthrough; fixes | README, licences, AI disclosure; tag | fixes | **RC1** 18:00 — `v1.0-prototype`, video recorded |
| D8 | Wed 24 Dec | — | submission (deck, video, repo link) by noon | — | **Submit** (confirm exact deadline on the portal) |
| Finale | 25 Dec – 7 Jan | P1/P2 items, Hinglish, bulk plan | macros/CSAT, scale write-up | live-adapter notes | finale hardening |

The demo deck and video are produced by the three humans on D6–D7 (see `07_DEMO_STRATEGY.md`), not by the Claude sessions.

---

## 9. What the humans do

| Human | Daily |
|---|---|
| Each operator | start/end Claude sessions with the protocol in `00` §12; read diffs before committing; run the app and click through their feature; keep the status file and issues honest; prepare to explain their code in the finale |
| Integration Owner (M2) | merge windows, issue #1, staging, reverts, contract disputes, dependency requests |
| All three | 15-minute sync after each merge window (what merged, what is blocked, contract questions); D6 bug bash with role scripts; D7 demo rehearsal |

---

## 10. Parallel-development failure modes and mitigations

| Failure mode | Mitigation |
|---|---|
| Incompatible APIs | contract-first DTOs; stubs at I0; generated OpenAPI snapshots + oasdiff breaking check; schemathesis conformance |
| Schema disagreements | schema per module; no cross-schema FKs; one Alembic branch per owner; `alembic check` in CI |
| Conflicting ownership | single-owner map + CODEOWNERS + ownership CI + pre-push hook + deny rules |
| Ambiguous requirements | contract fixes names, states and examples; demo scenario identifiers shared; IO decides within 1 h and records a contract note |
| Incomplete integration | milestone e2e suites I0–I3; provider-before-consumer merge order; revert-first recovery |
| One machine idle or overloaded | P1/P2 overflow; IO re-plans at each sync; fakes decouple timelines |
| Claude sessions drifting from the contract | CLAUDE.md rules, session protocol, contract notes read at every start, review against the contract |
| Usage limits on Claude Pro | two to three focused sessions per day; status files; targeted tests |
