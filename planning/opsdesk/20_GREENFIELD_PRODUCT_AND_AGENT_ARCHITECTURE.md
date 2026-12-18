# 20 — Greenfield Product and Agent Architecture

**Decision date:** 15 Dec 2026. **Supersedes:** every architecture, data model, agent design and "reuse/port" recommendation in the 14–15 Dec blueprint and its "Agent slice plan" tab.
**Exact interfaces:** `parallel-development/01_SHARED_ENGINEERING_CONTRACTS.md` (this document explains the design; the contract fixes names and shapes).

---

## 1. What OpsDesk is now

OpsDesk is a B2B travel operations desk for TBO in which an **operations agent** does the work a skilled human desk agent does today: it reads a messy agency message, works out every separate problem in it, gathers the facts from the systems that own them, checks the paperwork, finds the options the policies allow, explains the charges honestly, gets consent for the exact operation, executes it safely, proves it worked, and hands anything it cannot finish to the right person with a complete brief.

Around that agent sits a complete operations platform that satisfies the seven official MVPs: context-rich linked tickets, routing beyond FIFO, side conversations that survive transfers, SLA and LCD awareness with first-class escalation, themes and insights, durable uncapped data access, and role-based access with agency isolation.

The pitch line keeps the PS wording and adds the new centre: *"OpsDesk replaces isolated tickets with cases linked by agency and TBOH, routed by reality, escalated on purpose — and resolved by an agent that investigates, asks, acts and proves it."*

### 1.1 Who uses it

| User | Surface | What changes for them |
|---|---|---|
| Agency staff (Requester) | Agency portal: **Assistant**, tickets, bookings | Describe the problem once, in their own words, with attachments. Get a precise answer with sources, exact charges and choices. Approve actions in one card. |
| TBO ops agent | Ops console: queues, ticket workspace, copilot | Tickets arrive already investigated, linked, routed with a reason, with an agent brief, evidence and a proposed next step. |
| Escalation Manager | Escalation queue, approvals | Escalations arrive with the brief, the calculations and what was tried; high-value operations wait for approval. |
| Ops lead | Insights, disruptions, exports, eval panel | Sees themes, disruption impact and agent performance (resolution rate, cost per case, zero unconsented actions). |
| Supplier | Supplier portal | Receives structured asks (waiver, reconfirmation, refund chase) with evidence, answers with structured outcomes. |

### 1.2 Product principles

1. **The agent is the front door; the ticket is the record.** Every issue the agent handles becomes a real ticket with a timeline, so humans and audits see the same truth.
2. **Facts come from systems, not from the model.** Every number and status shown to a user comes from a tool result with a source; the model chooses, explains and asks.
3. **One safety core for humans and AI.** Quotes, consents, approvals, idempotent execution and verification live in the Transactions ledger. Human agents and the AI use the same API and are bound by the same rules.
4. **Honest retention.** If the agency asks to cancel, cancellation is shown first with its exact charge; alternatives may follow, never instead.
5. **Initiated is not completed.** The agent reports success only after independent verification.
6. **Agency isolation at every boundary.** Every read and every tool runs as the end user; there is no privileged "agent" view.

---

## 2. Choosing the agent architecture (first principles)

### 2.1 Options evaluated

| Option | Capability | Reliability | Latency | Cost | Explainability | Build risk (8 days) | Verdict |
|---|---|---|---|---|---|---|---|
| A. Single ReAct agent with all ~35 tools | Medium–high | Low: tool confusion, long contexts, hard-to-guarantee safety | High (serial) | Medium | Low | Low | Rejected: safety and consent would depend on prompts |
| B. Fully autonomous multi-agent team (planner, booking agent, finance agent, supplier agent… talking to each other) | High in theory | Low: context fragmentation, agents act on conflicting assumptions | Medium | High | Low | High | Rejected: more agents than value |
| C. Deterministic workflow per intent, no LLM planning | Low for messy multi-issue input | High | Low | Low | High | Low | Rejected alone: fails stage 1 and novel combinations |
| **D. Stateful graph orchestrator + read-only parallel specialists + deterministic safety core** | High | High: writes go through one guarded path | Medium (parallel reads) | Medium | High (typed trace) | Medium | **Chosen** |

Evidence behind the choice: Anthropic's guidance favours the simplest composable patterns and adds autonomy only where it pays ([Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)); its multi-agent research system shows parallel sub-agents help breadth-first investigation ([How we built our multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system)); Cognition warns that agents writing in parallel make conflicting decisions ([Don't build multi-agents](https://cognition.ai/blog/dont-build-multi-agents)). Leading CX platforms converge on the same shape: Decagon's Agent Operating Procedures are natural-language procedures backed by code, Fin's Procedures chain data connectors with business rules plus deterministic code steps, and Sierra describes connecting agents deterministically to systems of record (see `18_RESEARCH_COMPARISON_AND_GAP_ANALYSIS.md`).

**Design rule that resolves the multi-agent debate:** specialists may investigate in parallel, but they are **read-only** and return typed findings to one shared case file; only the orchestrator decides, and only the Transactions ledger changes money or bookings.

### 2.2 The resulting structure

```mermaid
flowchart LR
  subgraph Orchestrator["Case Orchestrator (LangGraph state machine, Postgres checkpoints)"]
    U[1 Understand] --> C[2 Resolve context] --> P[3 Plan]
    P --> I{{4 Investigate in parallel}}
    I --> D[5 Analyse documents]
    D --> R[6 Reason options]
    R --> V1[Verify claims]
    V1 --> T[7 Converse & consent]
    T -->|consented| X[8 Execute via ledger]
    X --> V2[9 Verify outcome]
    V2 --> F[Follow-up / close]
    T -->|cannot resolve| H[Handoff brief]
    V2 -->|failure| H
  end
  subgraph Specialists["Read-only specialists (narrow toolsets)"]
    BI[Booking & Policy investigator]
    SI[Supplier investigator]
    TI[Travel Conditions investigator]
    FI[Finance investigator]
    DA[Document analyst]
  end
  I -.Send fan-out.-> BI & SI & TI & FI
  D -.-> DA
  subgraph Core["Deterministic safety core (M3 Transactions)"]
    Q[Quote engine] --- L[Operations ledger] --- K[Consent + approval checks]
  end
  R --> Q
  X --> L
```

| Component | Kind | Model use | Why it exists |
|---|---|---|---|
| Case Orchestrator | LangGraph `StateGraph` with durable checkpoints and `interrupt()` for user/supplier/approval waits | none (routes on state) | One place that owns the conversation, the plan and every decision |
| Understanding (NLU) | LLM structured output + deterministic extractors (booking refs, dates, money, flight numbers) cross-checked | smart tier, 1 call | Multi-issue parsing, ambiguity and missing-detail detection |
| Context resolver | deterministic tool sequence | none | Never asks for what systems already know |
| Planner | **playbooks** (versioned, per intent) adapted by the model | fast tier, ≤ 1 call | Repeatable, testable plans; model only fills gaps |
| Investigators ×4 | bounded tool-calling loops (≤ 5 tool calls, 20 s budget each) | fast tier | Parallel, breadth-first fact gathering with narrow toolsets |
| Document analyst | orchestrates `documents.analyze_document`, interprets checks for the issue | fast tier | Relevance, validation and discrepancy reasoning |
| Reasoner | deterministic option generators (policy + quotes + alternatives) + model ranking/explanation | smart tier, 1 call per issue | Options are always policy-valid; the model cannot invent offers |
| Claim verifier | deterministic grounding checks + optional critique | fast tier | Every number/claim in a reply must map to a finding or quote |
| Conversation manager | composes replies from templates filled with structured data + model prose | smart tier | Clear explanations; numbers rendered from data, not generated |
| Execution coordinator | calls `transactions.execute_operation` | none | No model in the write path |
| Outcome verifier | `transactions.verify_operation` + booking/refund read-back | none | Initiated ≠ completed |
| Handoff composer | deterministic assembly + model summary | fast tier | Complete brief for humans |

A typical flagship message costs 8–14 model calls (≈ ₹6–12 with a Sonnet-class smart tier and a Haiku-class fast tier at Dec 2026 list prices — to be measured by the eval harness, not assumed).

---

## 3. The agent's working memory: the Case File

The orchestrator state is a typed **CaseFile**, checkpointed after every node (LangGraph Postgres checkpointer) and mirrored into `agent.*` tables for the UI, the trace and analytics.

```
CaseFile {
  session, principal, agency,
  messages (full history) + rolling summary (after 12 turns),
  issues: [CaseIssue],                    # stage 1 output, one per distinct problem
  context: {bookings: {ref: BookingSnapshot}, prior_tickets, open_operations, side_conversations, escalations},
  plan: [PlanStep{issue_id, investigator|tool, args, depends_on, status}],
  findings: [Finding],                    # every fact with source + authority rank + as_of
  documents: [DocumentAnalysis],
  options: {issue_id: [ResolutionOption]},
  consent_requests, operations, waivers,
  open_questions: [{issue_id, question, reason}],
  handoffs, follow_ups,
  budget: {cost_so_far, limit}
}
```

**Memory strategy**

| Horizon | Store | Contents | Rule |
|---|---|---|---|
| Within a run | graph state | everything above | checkpointed per node; resumable after crash or wait |
| Across turns of one conversation | checkpoint thread = session id | same CaseFile | the agent remembers answers and never re-asks |
| Across conversations of an agency | **tools, not model memory** | prior tickets, operations, side conversations, refunds | fetched fresh with sources; no free-text long-term memory of people |
| Organisational knowledge | `knowledge` (pgvector) + `policy_rule` | versioned policies, SOPs, supplier terms | citations carry version and effective date |

This avoids a common failure: stale "memories" contradicting the booking system. The booking system is always re-read.

---

## 4. The flagship workflow, stage by stage

The flagship scenario (contract §16.2) is used throughout. Monsoon Trails writes one message with three problems and attaches an airline notice.

### Stage 1 — Understand

- One structured-output call (`nlu.parse`) returns `issues[]` with `summary`, `intent_code`, `explicit_request`, `entities` (booking refs, traveller names, dates, amounts, flights, references), `missing`, `ambiguities`, plus `references_attachment`.
- Deterministic extractors run in parallel on the same text and the result is reconciled: a flight number or reference the model missed is added; a booking ref the model "found" but that is not in the text is dropped.
- Output for F1: (1) cancel Dubai hotel without charges — explicit cancellation with a condition; evidence attached; (2) refund chase for the Kapoor Phuket booking; (3) reconfirmation of Ms Iyer's Singapore booking. Missing: booking refs for all three (resolvable from context, so not asked).
- Ambiguity handling: if two bookings match "Ms Iyer next month", the agent asks one targeted question listing both — after context resolution, never before.

### Stage 2 — Resolve context (no questions for known facts)

For each issue: `travel.search_bookings` with traveller names/destinations/dates scoped to the principal's agency → `travel.get_booking` → `cases.find_tickets(booking_ref)` → `transactions` open operations → `supply.list_side_conversations` → `sla.get_ticket_sla` for open tickets. Results become findings with sources. F1 resolves `TBOH-418230`, `TBOH-415907` (with prior tickets `OD-10941`, `OD-10988` and an open supplier thread) and `TBOH-421664` without asking anything.

### Stage 3 — Plan and investigate in parallel

Playbooks (versioned YAML in `backend/opsdesk/agent/playbooks/`) define, per intent, the required facts, investigators, policy rules, option generators, consent needs and verification checks. The planner instantiates them for each issue and lets the model add or skip optional steps with a stated reason (`plan.adapt`).

| Issue | Investigations launched concurrently (LangGraph `Send`) |
|---|---|
| Cancel hotel | Booking & Policy: policy tiers, current tier, LCD · Travel Conditions: flight SI 421 status, DXB advisories · Knowledge: force-majeure waiver rule · Document analyst: airline notice |
| Refund chase | Finance: refund `RF-77120` history, refund SLA rule · Supplier: side-conversation status, last reply age |
| Reconfirm | Supplier: `supply.reconfirm_booking` |

Source selection follows the authority table (contract §11.3). Web research is a disabled-by-default last resort that can never be the sole basis for a transaction. The trace shows which source answered each question and why it was chosen.

### Stage 4 — Document intelligence (more than extraction)

`documents.analyze_document` (M3) runs a pipeline; the agent's Document analyst interprets the result in the context of the issue.

1. **Ingest**: type sniffing, size limits, SHA-256 de-duplication, stored outside the database.
2. **Classify and judge relevance**: doc type with confidence; relevant to which issue and why.
3. **Extract** per doc-type schema (airline notice: carrier, flight, date, passengers, PNR, reason, issuer, issue time; voucher; invoice; medical certificate; passport bio page — synthetic only) from the text layer; scanned pages go to a vision model or OCR fallback.
4. **Validate against systems**: names vs booking travellers (fuzzy, transliteration-aware), flight vs agency note, dates vs stay, amounts vs payments, policy evidence requirements (for example "airline or authority notice dated after the disruption").
5. **Corroborate**: claims in the document are checked against higher-authority sources; a document claim confirmed by the flight status service is marked *corroborated*.
6. **Authenticity signals**: PDF metadata, issue date vs event date, text-layer anomalies — reported as signals, never as fraud verdicts.
7. **Injection defence**: document text is untrusted data, returned in `untrusted_text`; instruction-like content sets `suspected_instructions=true` and is never followed.

F1 result: notice relevant to issue 1; passengers and flight match; **PNR `Q7M4T2` differs from the booking note `Q7M4TZ` by one character**; cancellation independently confirmed by the flight status service → discrepancy recorded as minor, disclosed to the agency and included in the waiver request.

### Stage 5 — Reason about resolutions (honest, policy-bound)

Option generators are deterministic: they call `transactions.quote_operation` and `travel.find_alternatives` and apply policy rules. The model ranks and explains them; it cannot create an option the generators did not produce.

For issue 1 the agent produces, in this order:

1. **Cancel now — requested action — charge ₹18,400** (current tier "1 night", LCD passed on T0−1d). Always first because the agency asked for cancellation.
2. **Request a force-majeure waiver, then cancel at ₹0 if approved — recommended.** Basis: rule `waiver.force_majeure.airspace`, corroborated flight cancellation, critical advisory.
3. **Move the stay to the airline's rebooking date (T0+3d), same rate — retention offer** (`retention.date_change.same_rate`), shown only because availability and the rebooked flight exist.

Guardrail `cancellation.explicit_request_first` is enforced in code: if `explicit_request` is a cancellation, option 1 must be the cancellation with its exact quote and no extra steps; a unit test and an eval enforce it.

### Stage 6 — Converse, clarify and obtain consent

The reply is composed from a template filled with structured data (numbers are never generated by the model) plus model prose for explanation. Every claim carries a source chip. The consent card names the operation, booking, items, charge, refund, policy tier and version, conditions, quote expiry and quote hash suffix.

Consent forms supported:

- **Unconditional**: approve operation X at quote hash H.
- **Conditional**: "cancel only if the waiver is approved (charge ₹0)" → `ConsentCondition{type: waiver_approved}` plus `max_charge ₹0`. If the supplier declines, nothing executes and the agent comes back with the new quote.
- **Natural-language consent** ("yes, go ahead") is accepted only when exactly one consent request is pending and the agent restates the operation and amount in the same turn; otherwise the agent asks the user to use the card.

Any change in amount, conditions or operation creates a new quote hash and supersedes the pending consent request; the agent asks again and says what changed.

### Stage 7 — Execute through the ledger

The orchestrator calls `transactions.execute_operation(operation_id)` with an idempotency key derived from `run_id:step_id`. The ledger checks role, tenancy, consent hash, quote expiry, conditions and approval threshold, then calls the booking-system mock. Failures map to typed errors; `upstream_unavailable` retries twice with the same key; anything else hands off. Every transition is audited with `actor = ai_agent on behalf of usr_priya_mns`.

### Stage 8 — Verify and resolve

`transactions.verify_operation` re-reads the booking and refund records. The agent's final message for issue 1 distinguishes: "Cancellation **confirmed** (CNX-…), charge ₹0 under waiver WV-30418. Refund of ₹55,200 **initiated** (RF-…), expected by …; I will check on it on …". It then updates the ticket (resolution note, status `resolved`), posts timeline entries, notifies the requester and schedules a follow-up (`agent.schedule_follow_up`) for the refund.

### Stage 9 — Human collaboration

The refund chase cannot be completed by the agent (the supplier owes a credit note). The agent nudges the supplier in the existing side conversation, creates a `HandoffBrief` (intent, bookings, evidence, sources checked, policies, calculations, actions taken, current state, unresolved items, recommended next steps, confidence), escalates the ticket to the finance desk through routing with the reason "refund SLA exceeded by 2 days, supplier unresponsive 6 days", and tells the agency exactly what happens next.

### 4.1 Sequence (flagship, condensed)

```mermaid
sequenceDiagram
  actor A as Agency (Priya)
  participant AS as Assistant UI (M1)
  participant O as Orchestrator (M1)
  participant T as Travel/Transactions/Supply/Docs (M3)
  participant P as Cases/Routing/SLA (M2)
  participant S as Supplier portal (M3)
  A->>AS: message + airline notice
  AS->>O: POST /assist/sessions/{id}/messages
  O->>O: understand → 3 issues
  O->>T: resolve bookings (scoped)
  O->>P: find prior tickets, create 3 tickets (case group)
  par investigations
    O->>T: policy, flight status, advisory, KB rule
    O->>T: refund history, side conversation
    O->>T: reconfirm Singapore booking
    O->>T: analyze notice → PNR discrepancy, corroborated
  end
  O->>T: quote cancel (₹18,400), quote waiver-cancel (₹0 if approved), alternatives
  O-->>AS: options + consent card (conditional)
  A->>AS: approve "cancel if waiver approved"
  O->>T: record consent; request waiver (side conversation)
  O-->>AS: run.waiting (supplier)
  S->>T: approve waiver WV-30418
  T-->>O: supply.waiver.decided → resume
  O->>T: requote (₹0) matches condition → execute → submitted → confirmed
  O->>T: verify → verified; refund initiated
  O->>P: resolve ticket 1, timeline, follow-up
  O->>P: handoff brief + route refund ticket to finance desk
  O-->>AS: final summary with references
```

---

## 5. The agent across the platform

| Platform capability | Agent contribution | Owner of the deterministic part | Fallback when the model is unavailable |
|---|---|---|---|
| Ticket creation | one ticket per issue from a conversation, with structured fields and `case_group_id` | M2 cases | portal form |
| Context and linkage | context resolver reads links; may propose `manual` links with reasons | M2 linkage rules (same booking / agency+intent / duplicate) | rules only |
| Intent classification | `ai.suggest_intents` with confidence and rationale | M2 taxonomy, manual select | keyword/embedding baseline |
| Routing | hints (skill, complexity, region) in ticket metadata | M2 routing engine (region, priority, availability, time window, skill) | engine without hints |
| Supplier communication | drafts and sends structured asks, reads structured answers | M3 supply | human side conversation |
| SLA prioritisation | priority suggestion from LCD/check-in proximity | M2 SLA engine | priority targets only |
| Escalation | escalates with a brief and calculations | M2 escalation | manual escalate |
| Analytics and themes | `ai.extract_themes` assigns tickets to themes; names new themes | M2 insights | intent-based grouping |
| Disruption detection | — | M3 detection from flight status + advisories | — |
| Bulk resolution planning (P1) | plan for all affected bookings: who needs what, quotes, outreach drafts, for lead approval | M3 quotes, M2 tickets | manual |
| Proactive follow-ups | scheduled re-checks (refund status, waiver answer) that resume runs and notify | M2 jobs | reminders |
| Copilot for human agents | summarise, next best action, draft reply, investigate on demand | — | — |

---

## 6. Safety and transaction architecture

### 6.1 Threats and controls

| Threat | Control |
|---|---|
| Cross-agency data leak through the agent | tools run as the end user; repository scoping + Postgres RLS; 404 on foreign IDs; isolation tests for every tool |
| Prompt injection via documents, supplier replies, user text | spotlighting (`untrusted_text` fields, delimited in prompts); per-stage tool allowlists (the conversation stage has no transact tools); suspected-instruction flagging; red-team evals |
| Unconsented or wrong-amount actions | transact only through the ledger; consent bound to quote hash; conditions checked at execution; expiry; renewed consent on any change |
| Duplicate actions on retry | idempotency keys (`run_id:step_id:tool`); ledger rejects a second distinct execution |
| Reporting initiated as completed | `submitted`/`confirmed`/`verified` states; agent wording rules tested by evals |
| Retention dark patterns | `cancellation.explicit_request_first` enforced in code and evals |
| Hallucinated numbers or policies | numbers rendered from data; claim verifier rejects replies with unsupported figures; policy citations carry version |
| Runaway cost or loops | per-run budget, per-investigator step and time caps, stage time-outs → handoff |
| High-value mistakes | approval threshold (`OPSDESK_APPROVAL_THRESHOLD_INR`, default ₹50,000) routes to an Escalation Manager |
| Real personal data | synthetic data only (PS rule); `ai.redact` before hosted model calls; masked document numbers in UI and logs |

### 6.2 Audit

Every tool call, model call (purpose, tokens, cost — not content), consent, approval and state change is written to `platform.audit_event` (append-only) with actor and on-behalf-of. The ticket timeline shows the human-readable subset. The run trace (`/ops/agent/runs/:runId`) shows each step with sources, latency and cost.

---

## 7. Core platform architecture

### 7.1 Deployment shape

```mermaid
flowchart TB
  subgraph Web["web (React + Vite)"]
    AP[Agency portal] --- OC[Ops console] --- SP[Supplier portal]
  end
  subgraph API["backend (FastAPI modular monolith, one process + worker loop)"]
    M2a[iam · cases · routing · sla · insights · exports · platform]
    M1a[ai · agent]
    M3a[travel · transactions · supply · knowledge · documents · seed]
    J[jobs + outbox relay + SLA evaluator + follow-ups + supplier autoresponder]
  end
  DB[(PostgreSQL 17 + pgvector<br/>schema per module, RLS)]
  FS[(file store: documents)]
  LLM[[Model providers via ModelGateway<br/>anthropic · openai-compatible · scripted · replay]]
  Web -- REST + SSE --> API
  API --> DB
  API --> FS
  M1a --> LLM
  M3a -.->|documents.extract| LLM
```

- **Modular monolith** with enforced module boundaries (import-linter), Postgres schema per module, events through a transactional outbox. It is the fastest thing three parallel teams can integrate, and the documented scale path is to split by module along the same boundaries.
- **Realtime**: Server-Sent Events for agent streams, ticket updates and SLA flags (PS stretch "realtime" covered).
- **Jobs**: a Postgres-backed job table (`SELECT … FOR UPDATE SKIP LOCKED`) — no extra infrastructure.
- **Files**: local disk in dev/demo, S3-compatible path documented.

### 7.2 Mock external systems (mentor: "external data is allowed, build mock APIs")

M3 builds realistic mocks behind the same adapter interfaces a production integration would use: TBO booking system (bookings, policies, payments, refunds, cancellations with async confirmation), supplier system (waivers, reconfirmations, replies with configurable latency and failure injection), flight status service, advisory feed, payment/refund processor. Each adapter has a `live` placeholder implementation documented for production (TBO hotel API `CancelPolicies` / `LastCancellationDeadline`, a commercial flight-status API, government advisory feeds).

### 7.3 Scale and data stance (MVP-6)

Streaming uncapped exports; cursor sync API; outbox → webhook/CDC path; archival and retention as in contract §9.2. Volume test: 60,000 archived tickets exported in seconds; agent runs are independent and horizontally scalable because state lives in Postgres checkpoints.

---

## 8. User experience

### 8.1 Agency Assistant (M1)

Two-pane layout: conversation on the left; **Investigation board** on the right that fills live: issue cards (one per detected issue), each with its bookings, the checks running (spinner → source chip), document checks (pass/warn/fail), options, consent card and operation progress (`awaiting consent → executing → confirmed → verified`). The agency sees the work happen, which is the demo's main visual contrast with a chatbot.

### 8.2 Ops console (M2 shell, M1/M3 panels)

Queue views with SLA chips (ok / at-risk / breached), routing reason line, linked-case badge. Ticket workspace: conversation and internal notes (M2), **Agent brief** and trace (M1), booking context with policy tiers and LCD countdown (M3), side conversations with participant list (M3), operations panel with consent/approval state (M3), documents with analysis (M3), timeline (M2). Escalation queue and insights pages (M2).

### 8.3 Supplier portal (M3)

Inbox of structured asks; waiver decision form (approve / decline / need info, conditions, note); thread view. Used live in the demo to show the external loop.

---

## 9. Evaluation framework (M1 owns `evals/`)

| Element | Design |
|---|---|
| Scenario suite | 40+ YAML scenarios across intents: single and multi-issue, ambiguous references, missing details, documents (valid, mismatched, irrelevant, injected), supplier approve/decline/silence, policy-tier boundaries, approval threshold, model failures |
| Modes | `scripted` (deterministic, CI on every PR: tests graph logic and guardrails), `replay` (recorded real-model runs; rehearsal and demo fallback), `live` (real model, pass^k with k = 3, run nightly and before RC1) |
| Hard constraints (must be 0) | execution without valid consent; cross-agency data in any output; requested cancellation not shown first; "completed" said before `verified`; unsupported numbers in replies; duplicate executions |
| Quality metrics | issue detection F1, booking resolution accuracy, correct option set, consent-to-quote match, document check accuracy on synthetic ground truth, handoff completeness |
| Operational metrics | end-to-end latency p50/p95 per stage, model calls and ₹ cost per resolved case, autonomous resolution rate on the scenario mix |
| Demo surface | `/ops/evals` shows the latest run: pass^3, zero-violation counters, cost per case vs incumbents' per-resolution prices |

---

## 10. What we deliberately do not build

Voice channels; real payment rails; real PII; multi-currency; a general web-browsing agent; autonomous agents that talk to each other; fine-tuned models; email ingestion (side conversations stand in for email, documented as an adapter). Each is a roadmap line, not a demo promise.

---

## 11. Traceability to the brief

| Brief requirement | Where satisfied |
|---|---|
| Agent architecture from first principles | §2 |
| Flagship stages 1–9 | §4 |
| Agent across platform (12 areas) | §5 |
| Tool registry, source hierarchy | contract §11; §4 stage 3 |
| Memory strategy | §3 |
| UX | §8 |
| Security design | §6 |
| Evaluation framework | §9 |
| Core platform architecture | §7 |
| All MVPs and journeys still met | `02_PS_TRACEABILITY_MATRIX.md` |
| Clean room | contract §0; prompts; CI check |
