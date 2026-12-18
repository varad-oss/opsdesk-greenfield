# 01 — Executive Summary (regenerated 15 Dec 2026)

## Decision

OpsDesk will be built **from scratch** in a new private repository (`varad-oss/opsdesk-greenfield`), by **three Claude Code machines working in parallel** on dedicated branches with pull-request integration. The existing prototype and all other team projects are reference material only — no code, schema, prompt, UI, test, evaluation harness or configuration is reused. The **operations agent is the centre of the product**.

## What we are building

A TBO service desk where an agency describes a messy, multi-part problem in its own words and an agent:

1. understands every separate issue, entity and missing detail;
2. resolves bookings, history and status from systems instead of asking;
3. plans with versioned playbooks and investigates **in parallel** across the booking system, suppliers, flight status, advisories, the refund ledger, the policy knowledge base and uploaded documents, choosing the most authoritative source;
4. validates documents against bookings and policies and corroborates them;
5. compares the resolutions policies allow — a requested cancellation always first, with its exact charge — and offers honest retention alternatives;
6. obtains consent bound to the exact quoted operation (a changed quote needs new consent);
7. executes only through a deterministic **Transactions ledger** (authorisation, idempotency, approvals, audit);
8. verifies the result (initiated ≠ completed), updates tickets and timelines, schedules follow-ups;
9. hands what it cannot finish to the right human with a complete brief.

The platform around it meets all seven official MVPs and journeys A–E: linked context-rich tickets, routing beyond FIFO with reasons, side conversations whose recipients survive transfers, LCD-aware SLAs with first-class escalation, themes and insights, uncapped exports, and role-based access with strict agency isolation — including through the agent.

## Why it can win

- **Past winners** made one high-value TBO workflow complete, visible and measured (voyageVR's headset moment in 2024; TBO-One's agency CRM in 2.0; TBO Assemble's contract-to-check-in flow in 3.0). OpsDesk does this for TBO's costliest workflow — post-booking service cases (`19`).
- **Public 4.0 OpsDesk entries** implement ticketing with little agentic depth; none shows consented, verified multi-step resolution with suppliers and documents (`19` §3.6).
- **Incumbents** (Sierra, Decagon, Fin, Zendesk) are horizontal; OpsDesk is travel-B2B native and transaction-safe by design (`18` §3).

## Business case (estimates, assumptions in `03` §5)

Base case ≈ **₹8.5 L per month per 10,000 tickets** (labour, avoided LCD penalties, retained bookings, fewer repeat contacts) → ≈ **₹25 L a month** at the ~30,000 customer-initiated tickets TBO's automation does not resolve today. Model cost per resolved case targeted at ₹5–12 against $0.99–2.00 per-resolution vendor prices.

## Architecture in one line

FastAPI modular monolith with a Postgres schema per module and RLS; a LangGraph orchestrator with read-only parallel specialists; a deterministic ledger for every money/booking change; React portals for agencies, ops and suppliers; model providers behind a gateway with scripted and replay modes for tests and demos (`04`, `20`).

## How three machines build it in eight days

| Machine | Workstream | Branch |
|---|---|---|
| M1 | Agent Core — agent, AI services, evals, Assistant UI | `feature/agent-core` |
| M2 | Ops Platform — core, tickets, routing, SLA, escalation, insights, exports, shell, console; **Integration Owner** | `feature/ops-platform` |
| M3 | Travel Domain — booking mock, policy engine, ledger, suppliers and portal, flights/advisories, knowledge, documents, demo world | `feature/travel-domain` |

Contracts are frozen before code (`parallel-development/01`); each machine starts with contract-shaped stubs and provider fakes, so nobody waits. Integration happens at milestones I0 (D0), I1 thin slice (D1), I2 flagship (D3), I3 feature complete (D5), RC1 (D7), submission D8 (24 Dec). `main` is protected; PRs come from frozen snapshot branches; the Integration Owner merges with merge commits after required checks; reverts restore `main` within 30 minutes (`00`, `05`, `21`).

## Top risks

Scope versus eight days and Claude Pro usage limits (mitigated by the de-scope ladder and fakes), cross-machine incompatibility (contract-first, generated snapshots, milestone e2e), live-model reliability in the demo (replay recordings, deterministic safety logic), and private-repo branch protection needing GitHub Pro (Student Pack or fallback). Full register: `06`.

## What to do next

1. Repository owner creates the private repo and confirms GitHub Pro (`05` §2).
2. Machine 2 runs the bootstrap from prompt `03` §8.1 (D0 morning).
3. Each machine pastes its prompt (`02`, `03`, `04`) into Claude Code and starts the I0 backlog.
