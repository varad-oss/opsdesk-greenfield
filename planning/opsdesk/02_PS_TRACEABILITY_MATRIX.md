# 02 — Official PS Traceability Matrix

Source: OpsDesk problem statement (Challenge 1, "Building Software Faster" pack, TBO VoyageHack 4.0). The matrix in §1 is carried over **unchanged** from the 14 Dec blueprint, as instructed. §2 onwards map it to the greenfield build.

## 1. Official matrix (intact)

| ID | Requirement (spec, condensed) | What a judge must see | Journey |
|---|---|---|---|
| MVP-1 | Tickets carry title, description, agency, TBOH, priority, intent, check-in and LCD. Cases link by TBOH, agency and intent. Intent is picked manually or auto-suggested, not brittle keywords. Status runs New, Open, Pending, Escalated, Resolved, Closed. Every change lands on a timeline. | A new refund case shows two prior contacts on the same TBOH and intent, with a suggested intent and its confidence | A |
| MVP-2 | Assign, reassign, unassign. Route by at least two of region, time window, priority or ranking, availability. Views: triage, my queue, by region, by intent, linked cases. Show why a case was routed. | An urgent case lands with a named owner and a one-line reason, such as "Middle East desk, P1, agent online, skill: hotel refunds" | B |
| MVP-3 | Side conversations with an explicit recipient list, not bound to the ticket group. Recipients survive transfer. Internal notes differ from external replies. | A supplier thread keeps its recipients after the case moves to another team | C |
| MVP-4 | SLA from priority plus check-in or LCD proximity (regional calendar optional). At-risk and breached flags on the queue. Escalation to an Escalation Manager is a first-class action that changes owner and queue and shows on the timeline. | A case near its LCD turns at-risk, is escalated in one click, and is worked from the EM queue | D |
| MVP-5 | Theme tags or extraction. An insights view with this week's top themes and sample tickets. Optional link to a product item or bug. Stretch: AI assist over linked history. | The lead sees "refund delay" as a top theme, drills into sample cases, and files it to the backlog | E |
| MVP-6 | Durable storage. Export or API without a toy row cap. A documented path to large extracts and near-realtime sync. A retention and archival stance. | A 50,000-row export streams on screen; the README explains change-data capture and archival | E |
| MVP-7 | Requester sees own tickets; agent sees org queues; Escalation Manager gets the escalation queue and actions; lead gets lead views. Demo auth with documented users. No agency sees another agency's data. | Logged in as Agency B, nothing about Agency A leaks, through search, export or the AI agent | All |

## 2. Greenfield implementation mapping

| ID | Modules (owner) | Backlog | Proof (tests / e2e) | How the agent elevates it |
|---|---|---|---|---|
| MVP-1 | `cases` linkage, intents, timeline (M2); booking enrichment from `travel` (M3); `ai.suggest_intents` (M1) | M2-04, M2-08, M2-09, M1-01, M1-19 | `journey_a_linked_refund.spec.ts`; state-machine and linkage tests | agent creates one structured ticket per issue in a case group, with intent, booking, LCD and evidence |
| MVP-2 | `routing` (M2) | M2-10 | `journey_b_routing.spec.ts`; routing factor tests | agent passes skill/complexity hints; handoffs routed with the reason shown |
| MVP-3 | `supply` side conversations + portal (M3); ticket workspace slot (M2) | M3-07, M3-11 | `journey_c_side_conversation.spec.ts`; participant persistence tests | agent sends structured supplier asks (waiver, reconfirmation, refund chase) and resumes on answers |
| MVP-4 | `sla`, escalation (M2) | M2-11, M2-12 | `journey_d_sla_escalation.spec.ts`; frozen-clock SLA tests | agent escalates with a handoff brief and calculations; LCD-aware priority suggestions |
| MVP-5 | `insights` (M2); `ai.extract_themes` (M1) | M2-13, M1-19 | `journey_e_insights_export.spec.ts` (part 1) | themes extracted by AI; disruption themes link to bulk plans |
| MVP-6 | `exports`, cursor sync API, README stance (M2); archive volume (M3 seed) | M2-14, M3-13 | `journey_e_insights_export.spec.ts` (part 2); 60k-row performance test | agent runs and audit are exportable evidence |
| MVP-7 | `iam`, RBAC, RLS (M2); RLS in every schema (all); agent tools run as the user (M1) | M2-02, M2-15, M3-03, M1-04 | isolation suites per module; `agent_safety.spec.ts` | the agent is subject to the same isolation; cross-agency requests return "not found" |

## 3. Demo journeys

| Journey | Seed (contract §16.3) | e2e owner | Where it appears in the demo |
|---|---|---|---|
| A — linked refund | `TBOH-415907`, `OD-10941`, `OD-10988` | M2 | flagship issue 2 opens a third ticket on the same booking; linked panel shows two prior contacts |
| B — routing reason | live ticket by `usr_layla_flc` on `TBOH-430115`; Anita online, Omar offline | M2 | quick journey after the flagship |
| C — side conversation survives transfer | `OD-10996` transferred Omar → Anita; thread with `sup_azure_creek` + hotel contracting | M2 (+ M3 panel) | quick journey |
| D — LCD at-risk → EM | `OD-11002`, `OD-11007`, `OD-11011`; EM queue `OD-10972`, `OD-10979` | M2 | quick journey |
| E — insights + export | themes on ≥ 120 live tickets; 60,000 archived | M2 | closing proof of scale |

## 4. Other PS obligations

| Obligation | Where satisfied |
|---|---|
| Seed: ≥ 3 agencies, shared TBOH with repeat intents, 2–3 SLAs at risk, transferred ticket with active side conversation, EM queue 1–2, theme tags | contract §16.3 (M3 content, M2 persistence) |
| Runnable app + README | `make dev`; README (M2-19) |
| 3–5 minute demo | `07_DEMO_STRATEGY.md` |
| Optional architecture and cost contrast | `04_SYSTEM_ARCHITECTURE.md`; cost per case vs vendor pricing in `03_PRODUCT_STRATEGY.md` |
| Synthetic data and mock APIs only | contract §0, §16; CLAUDE.md rule 6 |
| Licences allow commercial use and are listed | contract §6.4; `scripts/licenses.sh`; README |
| AI coding assistants disclosed | commit trailers; PR template; README section |
| Clean commit history; individual contribution | merge commits only; workstream trailers; one owner per directory |
| Stretch: realtime, stronger intent, supplier portal, webhooks, CSAT, macros | SSE (M2-05/17), stronger intents (M1-19), supplier portal (M3-07/11), outbox→webhook path (contract §9.2), CSAT and macros (M2-21) |
