# 05 — Implementation Roadmap (recomputed for a greenfield build)

The earlier roadmap assumed most of the product existed and the job was to add an agent. It is replaced. Everything below is built from zero by three machines in parallel; detail per machine in prompts `02`–`04`, all 61 items in `parallel-development/06_TASK_BACKLOG.md`, calendar and critical path in `21` §5 and §8.

**Deadline assumption:** prototype submission on Wed 24 Dec 2026 (HireToday lists the event ending that day). Confirm the exact time on the Unstop/HireToday dashboard; if it is earlier, compress D6–D7, never I2–I3.

## 1. Scope (recomputed)

| Scope block | Size | Owner | Priority |
|---|---|---|---|
| Repository, CI, shared contracts in code | 1 day-person | M2 | P0 |
| Identity, tickets, linkage, intents, routing, SLA, escalation (MVP-1,2,4,7) | ~4 days | M2 | P0 |
| Insights, exports, scale stance (MVP-5,6) | ~1 day | M2 | P0 |
| Booking system mock, policy engine, Transactions ledger | ~2.5 days | M3 | P0 |
| Suppliers, side conversations, portal (MVP-3) | ~1.5 days | M3 | P0 |
| Flight status, advisories, disruptions, knowledge base, alternatives | ~1.5 days | M3 | P0 (bulk plan P1) |
| Document intelligence | ~1.5 days | M3 | P0 |
| Demo world (scenario, seed, archive) | ~1 day | M3 | P0 |
| Agent orchestrator, NLU, playbooks, investigators, reasoner, conversation, consent, resume, tickets | ~5 days | M1 | P0 |
| Document analyst, handoff, follow-ups | ~1.5 days | M1 | P0 |
| Evals and metrics panel | ~1 day | M1 | P0 |
| Frontends (shell, console, Assistant, travel panels, portal) | ~4 days split | all | P0 |
| Copilot, stronger intents/themes, bulk disruption plan, notifications, web research, macros/CSAT | ~2.5 days | all | P1/P2 |

## 2. Critical path and gates

`Bootstrap (D0 am)` → `I0 Contract Freeze v1 (D0 20:00)` → `ledger + booking (M3) ∥ orchestrator + consent (M1) ∥ tickets + platform (M2)` → `I1 thin slice (D1 22:00)` → `supplier loop + investigators + routing/SLA (I2, D3 22:00)` → `documents + handoff + evals + journeys (I3, D5 22:00)` → `RC1 (D7 18:00)` → `submit (D8)`.

| Gate | Must be true on `main` |
|---|---|
| I0 | app boots; every demo user logs in; every contract endpoint answers with contract-shaped stubs; CI green |
| I1 | thin-slice e2e: message → agent → quote → consent → execute → verify → ticket in triage |
| I2 | flagship happy path with real model + replay, including supplier waiver; journeys A, B, D |
| I3 | documents, handoff, follow-ups, insights, exports, isolation suite; journeys A–E + F1; evals in CI |
| RC1 | staging from a `stable-*` tag; three clean demo runs; README, licences, AI disclosure; video recorded |

## 3. Testing and validation timeline

| When | What |
|---|---|
| Every PR | unit/API tests, contract conformance, migrations, ownership, clean-room, security; e2e from I1 |
| Every merge window | `make e2e` on `main`, `stable-*` tag |
| D5 | evals v1 (scripted) in CI; isolation suite |
| D6 | live-model pass^3 run; latency/cost measurement; bug bash with role scripts (agency, ops agent, EM, lead, supplier) |
| D7 | three timed full demo runs on staging after `demo-reset` |

## 4. Deployment timeline

D3: staging pipeline skeleton (container + managed Postgres) · D5: staging from `stable-*` at I3 · D6: replay recordings loaded on staging · D7: freeze `v1.0-prototype`, demo snapshot.

## 5. Demo preparation timeline

D4: draft demo script and deck outline (humans) · D6: rehearsal 1, adjust timings · D7: rehearsal 2, record video (3–5 min), finalise 10-slide deck · D8: submit.

## 6. If we fall behind — de-scope ladder (in this order)

1. Drop P2 items (Hinglish, macros/CSAT, live-adapter notes).
2. Drop P1 items (copilot, bulk plan, notifications, web research, stronger intents — keep baselines).
3. Documents: keep the airline notice + injected voucher only (other doc types later).
4. Flagship: keep issues 1 and 3 autonomous; issue 2 becomes "investigate + handoff" only (it already is).
5. Never cut: consent binding, verification, isolation, journeys A–E, demo reset.

## 7. Finale window (26 Dec – 7 Jan, if shortlisted)

Harden live-model reliability, add P1 items, prepare individual Q&A per workstream, refresh replay recordings, rehearse on the finale laptop and network, prepare an offline fallback video.
