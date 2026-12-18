# 07 — Demo Strategy (regenerated)

**Goal:** in the first 30 seconds the judge sees an agent *working* — not a chatbot answering. In the next three minutes they see it finish a real multi-step job safely, inside a platform that meets every MVP. In the last minute they see proof: isolation, injection resistance, evals and money.

## 1. Explainer video (prototype round, target 4:30, max 5:00)

| Time | Screen | Narration (gist) |
|---|---|---|
| 0:00–0:20 | title over the ops console | TBO handles ~45k agency cases a month; about a third are automated; the rest are the hard ones. Watch one. |
| 0:20–0:45 | Agency Assistant (Priya, Monsoon Trails) | she pastes the three-problem message and attaches the airline notice; the Investigation board splits it into three issue cards and finds all three bookings without asking |
| 0:45–1:15 | board fills live | parallel checks appear with source chips: booking system (policy tier, LCD in Dubai time), flight status (SI 421 cancelled), advisory (DXB airspace), knowledge base (force-majeure waiver rule), refund ledger (RF-77120 stuck 9 days), supplier reconfirmation (HL-55102) |
| 1:15–1:35 | document check card | notice relevant; names and flight match; **PNR differs by one character**; cancellation independently confirmed by flight status → "minor discrepancy, disclosed" |
| 1:35–2:00 | options + consent card | 1) cancel now ₹18,400 (requested — shown first); 2) waiver, then cancel at ₹0 (recommended); 3) move to the rebooked date, same rate. Priya approves "cancel only if waiver approved" — the card shows the quote hash |
| 2:00–2:25 | split screen: supplier portal | Azure Creek approves waiver WV-30418; the agent resumes, re-quotes ₹0 (condition met), executes: submitted → **confirmed** CNX-… → **verified**; refund ₹55,200 **initiated**, follow-up scheduled |
| 2:25–2:40 | issue 2 | refund SLA exceeded; supplier nudged; **handoff brief** routed to the finance desk; Priya told exactly what happens next |
| 2:40–3:40 | ops console (Anita, then Esha, then Vikram) | the three tickets in one case group; Journey A linked contacts; Journey B live routing with reason; Journey C side-conversation recipients after transfer; Journey D at-risk → one-click escalation → EM queue with the brief; Journey E top themes + a 60,000-row export streaming |
| 3:40–4:15 | trust and proof | log in as another agency and ask about TBOH-418230 → "not found"; upload the injected voucher → flagged, ignored; eval panel: 40+ scenarios, pass^3, **0** unconsented or duplicated actions, cost per resolved case vs $0.99–2.00 vendor prices |
| 4:15–4:40 | architecture slide | orchestrator + read-only specialists + deterministic ledger; modular monolith; adoption path shadow → assisted → autonomous |

Recording rules: replay mode for the model (deterministic timing), autoresponder `manual` with the supplier screen driven by a teammate (or `auto` with 20 s), `demo-reset` immediately before recording, 1080p, captions for key numbers, no real names or data on screen.

## 2. Live finale (if shortlisted; plan for 8 minutes + Q&A)

Same storyline, slower, with one live variation chosen by the judges (e.g., "decline the waiver" → agent re-quotes and asks again; or "ask as Agency B"). Keep replay as the default and live model as an opt-in on stage.

## 3. The 10-slide prototype deck

1. **OpsDesk** — "Cases linked by agency and TBOH, routed by reality, escalated on purpose — resolved by an agent that investigates, asks, acts and proves it."
2. **The problem** — TBO volumes, the hard two-thirds, PS pains (isolated tickets, FIFO, lost recipients, LCD-blind SLAs).
3. **The solution** — the nine agent stages on one line; humans in the loop where it matters.
4. **Flagship storyboard** — six frames of F1.
5. **Every MVP, every journey** — 7 MVPs × journeys A–E with ticks.
6. **Trust architecture** — consent bound to the quote, ledger states, verification, isolation through the agent, injection defence.
7. **Architecture and stack** — diagram, modules, scale path, licences.
8. **Business impact** — conservative/base/ambitious table; ₹25 L/month base at TBO scale; cost per case vs vendors.
9. **Adoption with TBO's systems** — shadow → assisted → autonomous; supplier notifications, voice bots, connectors.
10. **Evidence and team** — eval metrics, test counts, who built what (M1/M2/M3), AI coding assistants used and for what.

## 4. Pre-demo checklist

- `stable-*` tag deployed; `make demo-reset` run; health check green.
- Replay recordings present for F1 and the safety scenarios; budget limits set.
- Browser profiles logged in: Priya (agency), Anita (ops), Esha (EM), Vikram (lead), Azure Creek (supplier), Arjun (agency B).
- Autoresponder mode decided; network fallback (local run) tested; pre-recorded video on the laptop.

## 5. Fallbacks

| Failure | Fallback |
|---|---|
| Model provider slow/down | replay mode (default) → scripted mode |
| Supplier step slow | autoresponder `auto` |
| Staging down | local `make dev` on the presenter laptop (same seed) |
| Anything else | switch to the recorded video at the same timestamp |

## 6. Q&A preparation

| Likely question | Answer in one breath | Evidence |
|---|---|---|
| "Is this just a chatbot with tools?" | No: the model cannot execute; a stateful orchestrator plans, read-only specialists investigate in parallel, and a deterministic ledger executes only consented quotes and verifies outcomes | trace view; contract §11, §13 |
| "What if the price changes after consent?" | the quote hash changes, consent is superseded, the agent asks again | eval scenario; ledger tests |
| "How do you stop data leaks between agencies?" | tools run as the user; RLS in Postgres; 404 on foreign IDs; tested per module and through the agent | isolation suites |
| "Prompt injection in PDFs?" | document text is untrusted data, spotlighted, flagged, never instructions; transact tools are not model-visible | red-team evals |
| "How does it fit TBO's existing automation?" | consumes supplier-notification events, accepts voice transcripts, mirrors TBO Connectors; targets the cases automation does not close | `18` §4 |
| "Real APIs?" | mocks are shaped like TBO's (`CancelPolicies`, LCD); adapters swap to live APIs | module READMEs |
| "Cost and latency?" | measured: ₹ per resolved case and p50/p95 per stage from the live eval run | eval panel |
| "Who built what?" | M1 agent, M2 platform and integration, M3 travel domain; merge-commit history per workstream | Git history |
| "Did you reuse your earlier prototype?" | no — greenfield, clean-room rule enforced in CI and PR declarations | repo, CI |
