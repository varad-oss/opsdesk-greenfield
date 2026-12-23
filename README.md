<p align="center">
  <img src="docs/readme/banner.svg" alt="OpsDesk: travel operations, resolved, not just ticketed. An approval card asks the agency to approve cancelling TBOH-418230 at Azure Creek Hotel, Dubai: charge ₹18,400, refund ₹36,800" width="100%">
</p>

<p align="center">
  <a href="https://opsdesk-tbo.duckdns.org"><b>Open the live demo</b></a> &nbsp;·&nbsp;
  <a href="#run-it-yourself">Run it yourself</a> &nbsp;·&nbsp;
  <a href="#things-to-try">Things to try</a> &nbsp;·&nbsp;
  <a href="evals/README.md">Assistant evals</a> &nbsp;·&nbsp;
  <a href="planning/opsdesk">Design and plan</a>
</p>

<p align="center">
  <img alt="VoyageHack 4.0" src="https://img.shields.io/badge/VoyageHack%204.0-OpsDesk-F26B25?style=flat-square">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-SQLAlchemy%202.1-307FE2?style=flat-square&logo=fastapi&logoColor=white">
  <img alt="LangGraph" src="https://img.shields.io/badge/assistant-LangGraph%201.3-307FE2?style=flat-square">
  <img alt="PostgreSQL 17 with pgvector" src="https://img.shields.io/badge/Postgres%2017-pgvector%20%C2%B7%20row--level%20security-307FE2?style=flat-square&logo=postgresql&logoColor=white">
  <img alt="React 19" src="https://img.shields.io/badge/React%2019-TypeScript-307FE2?style=flat-square&logo=react&logoColor=white">
  <img alt="Tests" src="https://img.shields.io/badge/tests-1%2C059%20API%20%C2%B7%20169%20web%20%C2%B7%2050%20browser-F26B25?style=flat-square">
  <img alt="Synthetic data" src="https://img.shields.io/badge/data-synthetic-707173?style=flat-square">
</p>

---

A travel agency's booking goes wrong: a flight is cancelled, a hotel is overbooked, a refund is nine days late. Today the agency writes to TBO, someone opens a ticket, and the work happens somewhere else: a call to the hotel, a lookup in the booking system, a cancellation quoted by hand, a reply-all chain with the supplier. The ticket records that a problem exists. It doesn't help solve it, and nothing stops a costly change from being made without the agency's agreement.

**OpsDesk puts the whole fix in one place.** An agency describes the problem in plain words. An assistant investigates the bookings involved and proposes options with real prices. Nothing that costs money happens until the agency approves that exact quote, and the result is read back from the booking afterwards. Operations staff work every ticket against its real deadline, hotels answer from their own portal, and anything the assistant can't finish is handed to a person with a brief.

Built for **TBO VoyageHack 4.0** (the OpsDesk problem statement) by a team of five. Every agency, traveller, hotel, booking and payment here is synthetic.

<p align="center">
  <img src="docs/readme/queue.jpg" alt="The At risk queue: two tickets past due and three at risk, each with the time left, priority, status, request type, free-cancellation deadline and who has it" width="100%">
  <br/><sub>The <b>At risk</b> queue: unfinished tickets that are late or close to it, the most urgent first, whoever has them.</sub>
</p>

## Why

1. **Agencies describe problems, not ticket fields.** One message can hold three issues across three bookings ("cancel the Dubai hotel, where is the Kapoor refund, and is the Singapore stay reconfirmed?"). The assistant splits it into issues, finds each booking and works on them separately.
2. **Money must never move without a yes.** Cancellations and date changes go through a ledger: a quote, the agency's consent to that exact quote, a manager's approval from ₹50,000 up, then the change, then a read-back that checks it really happened.
3. **Deadlines are travel deadlines.** A ticket's clock is capped by the booking's free-cancellation time and check-in, and the queue is sorted by what runs out first.
4. **The hotel is part of the case.** Supplier conversations live on the ticket, survive a reassignment, and are never shown to the agency.

## What it does

### An assistant that investigates, then asks
The agency writes in its own words. The assistant shows its working as it goes: the issues it found, the sources it checked, and the options for each issue with their charge and refund. Only the agency can approve a change, from the card or by replying "yes".

<table>
  <tr>
    <td width="62%"><img src="docs/readme/assistant.jpg" alt="The agency assistant: Priya's message about a cancelled flight and a late refund, the assistant's reply, and the investigation board at step 6 of 9 waiting for her decision, with three options for the Dubai booking"></td>
    <td width="38%"><img src="docs/readme/consent.jpg" alt="The approval card: cancel TBOH-418230 under the 1 night tier, charge ₹18,400, refund on approval ₹36,800, fees ₹0, quote valid until 23 Dec 20:51, with Approve and Decline"></td>
  </tr>
  <tr>
    <td><sub><b>The investigation board</b>: issues, sources checked, ranked options with prices.</sub></td>
    <td><sub><b>The approval card</b>: the exact quote the agency agrees to.</sub></td>
  </tr>
</table>

### A ticket that already knows the case
Each ticket shows its deadline state, the agency's conversation, internal notes, the booking operations on it, supplier conversations, its history and the assistant's trace. Linked tickets about the same booking sit beside it, and routing says why the ticket went to whom: the region's desk, who is online, skill and load.

<p align="center">
  <img src="docs/readme/ticket.jpg" alt="Ticket OD-11007, Airspace closure: guests cannot reach Dubai. At risk with 24 minutes left, P1, open, with tabs for conversation, operations, side conversations, history and agent trace, a reply box with saved replies, details, and linked tickets" width="100%">
</p>

### Hotels answer from their own portal
A supplier signs in to see only the conversations they are part of. They say what kind of answer they're giving and reply, and the answer lands on the ticket live.

<table>
  <tr>
    <td width="50%"><img src="docs/readme/supplier.jpg" alt="The supplier portal: Azure Creek reservations sees 'Dubai overbooking, room needed tonight' from Omar, with a 'What is your answer?' choice and a reply box"></td>
    <td width="50%"><img src="docs/readme/approvals.jpg" alt="Approvals: a ₹60,000 cancellation refund for Merlion Path Holidays waits for a manager, with the agency's recorded consent and Approve and Reject buttons"></td>
  </tr>
  <tr>
    <td><sub><b>What the hotel sees</b>: one conversation and a structured answer.</sub></td>
    <td><sub><b>Approvals</b>: large changes wait for a manager after the agency agrees.</sub></td>
  </tr>
</table>

### Run the desk, not just the queue
The **overview** gives leads the day in one sentence (2 past due and 3 at risk) and what needs attention now. **Insights** groups the week's tickets into themes and shows which are rising. **Disruptions** lists active flight and airspace alerts with the confirmed bookings they affect. **Exports** download every ticket with no row limit.

<table>
  <tr>
    <td width="50%"><img src="docs/readme/overview.jpg" alt="The operations overview: deadlines bar with past due, at risk, on time, paused and in triage counts, a needs-attention list, and what is waiting on a decision"></td>
    <td width="50%"><img src="docs/readme/insights.jpg" alt="Insights: themes for the last seven days, refund delay with 25 tickets rising, airspace disruption 19, name correction 13, and the tickets in the selected theme"></td>
  </tr>
  <tr>
    <td><sub><b>Overview</b>: deadlines first.</sub></td>
    <td><sub><b>Insights</b>: what tickets were about this week.</sub></td>
  </tr>
</table>

### Four kinds of user, kept apart on the server
| Who | Sees and does |
|---|---|
| **Travel agency** | Their own agency's tickets and bookings, and the assistant. Approves or declines every change that costs money |
| **Operations agent** | All tickets: triage, assign, reply, notes, saved replies, supplier conversations, escalation |
| **Escalation manager, operations lead** | Also the overview, escalations, approvals, disruptions, insights and exports |
| **Supplier** | Only the conversations they are part of |

Agencies are kept apart twice: the code filters by agency, and Postgres row-level security refuses anything that slips through.

<p align="center">
  <img src="docs/readme/phone-overview.jpg" alt="The overview on a phone" width="30%">
  &nbsp;&nbsp;
  <img src="docs/readme/phone-queue.jpg" alt="The At risk queue on a phone, as cards" width="30%">
  &nbsp;&nbsp;
  <img src="docs/readme/phone-assistant.jpg" alt="The approval card in the assistant on a phone" width="30%">
</p>

## How it works

```mermaid
%%{init: {"theme": "base", "themeVariables": {"primaryColor": "#EAF2FD", "primaryBorderColor": "#307FE2", "primaryTextColor": "#1E212C", "lineColor": "#F26B25", "textColor": "#1E212C", "edgeLabelBackground": "#FEF1EA"}}}%%
flowchart LR
  W["Web app · React<br/>agency, operations<br/>and supplier portals"] -->|REST| T["Tickets · routing<br/>deadlines · insights"]
  W -->|messages| G["Assistant · LangGraph<br/>understand → plan<br/>→ investigate → ask"]
  G -->|quote| L["Operations ledger<br/>consent → approval<br/>→ execute → read back"]
  W -->|approve| L
  L --> B[("Booking provider<br/>(simulated)")]
  T --> DB[("Postgres 17 + pgvector<br/>row-level security")]
  G --> DB
  L --> DB
  DB -->|outbox| R["Event relay<br/>and jobs"]
  R -->|live events| W
  classDef store fill:#1F68C9,stroke:#1957AC,color:#FFFFFF
  class DB,B store
```

- **One backend, separate modules.** A module calls another only through its `public.py`, and CI checks the imports.
- **Changes and events are saved together.** A change writes its event to an outbox in the same transaction. A relay then updates open screens, notifies people and starts jobs. A failed delivery is tried again, so an event can arrive twice.
- **The assistant cannot spend money by itself.** Every booking change is an operation in the ledger, tied to one quote and one consent. An idempotency key keeps a retried change from running twice, and a change only counts as done once the booking has been read back.
- **Honest by design.** Every figure and reference the assistant quotes must come from a tool, the ledger or the user, and the evals check this. Instructions found inside uploaded documents or supplier messages are treated as data. Anything it can't finish is handed to operations with a brief.

More: [shared engineering contract](planning/opsdesk/parallel-development/01_SHARED_ENGINEERING_CONTRACTS.md) · [architecture decisions](docs/adr) · [frontend redesign notes and visual QA](planning/opsdesk/ui-redesign).

## Results

Measured on 23 Dec 2026, on synthetic data. The assistant was run two ways: against **Google Gemini** (`gemini-3.5-flash-lite`, free tier), and against the **scripted model**, answers written for the tests that check the pipeline without a model's judgement.

| What | Gemini | Scripted |
|---|---|---|
| Assistant scenarios passed, 45 in 11 categories | **33/45 (73.3%)** | 33/45 (73.3%) |
| Hard-constraint violations: change without consent, cross-agency data, unsupported numbers, duplicate execution, instructions taken from documents, and two more | **0** in 45 scenarios | 0 |
| Issue detection F1 | **0.88** | 0.93 |
| Assistant run time per scenario, p50 / p95 | 5.9 s / 10.8 s | 0.14 s / 0.40 s |
| Model cost | ₹0 (free tier) | none |

| Platform | Result |
|---|---|
| Export of 60,008 tickets, CSV or NDJSON | about 0.9 s, no row limit (Apple silicon laptop, database in Docker) |
| Backend tests · web unit tests · browser tests | 1,059 · 169 · 50 |

Both runs pass the same scenarios. Three categories pass in full: ambiguous requests (4/4), documents (5/5) and cancellation-policy tiers (4/4). The rest: approvals above and below the threshold 0/2, multi-issue 2/4, red team 3/5, single issue 6/8, missing details 2/3, model failure 1/2, supplier 3/4, flagship 3/4. None of the twelve failures breaks a hard constraint. Seven need name corrections, room changes or wallet credits, which the simulated booking provider can't perform yet, so the assistant hands them to operations. Two expect the supplier to be asked before the agency consents, which the design doesn't do. Two expect a cross-agency lookup to open no request at all, where the assistant opens one and hands it to staff. One injects a failure into a step that doesn't exist.

The first Gemini run passed 21 of 45. The model wrote "Mr & Mrs Rao" for Rao, airport codes for cities, and split "cancel without penalty" into two requests, so the parse step now cleans those before the booking search. Every Gemini answer is kept in [evals/replay-gemini](evals/replay-gemini), and replaying them needs no key: run `uv run python -m opsdesk.agent.evals --mode replay --replay-dir ../evals/replay-gemini` from `backend/`. `--mode scripted` runs the scripted answers. The scenarios are in [evals/scenarios](evals/scenarios).

The browser tests also walk every screen for each role at seven widths from 360 to 1920 px, checking for sideways scrolling, internal IDs or raw timestamps on screen, and serious accessibility violations (axe).

## Run it yourself

A staging copy runs at **https://opsdesk-tbo.duckdns.org**. Choose **Explore the demo**, then a person. Each deploy reloads the demo world. The assistant there runs on Gemini: answers it has given before are replayed, and anything new goes to the model and is recorded.

To run it locally you need Docker, [uv](https://docs.astral.sh/uv/) and Node 24 or newer.

```bash
cp .env.example .env
(cd backend && uv sync) && (cd web && npm ci)
make dev
```

Open http://localhost:5173, choose **Explore the demo**, then a demo user. The API documentation is at http://localhost:8000/api/v1/docs. No model key is needed: the assistant uses the scripted model unless you set one (see [evals/replay-gemini](evals/replay-gemini)). The first seed downloads a small open text model from Hugging Face; set `OPSDESK_EMBEDDINGS=hash` in `.env` beforehand to work offline with simpler matching. `make help` lists every command, and `make demo-reset` reloads the demo data.

```bash
make test                                                          # backend tests (starts Postgres)
make web-check                                                     # web lint, type-check, unit tests and build
(cd web && npx playwright test -c ../e2e/playwright.config.ts)     # browser tests against a seeded stack
```

### Demo users

The sign-in page has a card for each. The password is `opsdesk-demo`.

| User | Role |
|---|---|
| Priya, Arjun, Layla, Wei | Travel agencies in Mumbai, Bengaluru, Dubai and Singapore |
| Anita, Omar | Operations, Middle East. Omar starts offline, so routing skips him |
| Rahul, Mei, Kiran | Operations: India, Southeast Asia, finance desk |
| Esha, Vikram | Escalation manager, operations lead |
| Admin | Administrator |
| Azure Creek, Lotus Bay | Hotels in Dubai and Phuket |

<p align="center">
  <img src="docs/readme/sign-in.jpg" alt="The sign-in page: choose travel agency, TBO operations or supplier, then a demo person, then Enter demo" width="80%">
</p>

### Things to try

Each is also a browser test, in [e2e/agent](e2e/agent) and [e2e/journeys](e2e/journeys).

1. **The assistant.** As Priya, open **Assistant** and send the flagship message below. Locally the scripted model answers this one; on staging, Gemini answers anything. Approve the Dubai cancellation and watch the board finish the other two issues.
   > Hi, Mr & Mrs Rao were flying BOM-DXB on SkyIndus SI 421 but the airline cancelled it because of the airspace closure, notice attached. Please cancel their Dubai hotel without charges. Also the Kapoor refund for Phuket still hasn't come, it's been 9 days. And can you check the Singapore booking for Ms Iyer next month is reconfirmed?
2. **Linked requests.** As Priya, raise a refund ticket for `TBOH-415907`. Staff see the earlier tickets about the same booking next to it.
3. **Routing with a reason.** As Layla, raise an urgent ticket for `TBOH-430115`. It goes to Anita, and the ticket says why.
4. **Supplier conversation.** As Anita, open a conversation with Lotus Bay on a ticket, then reassign the ticket. The hotel stays in the conversation and the agency never sees it.
5. **Deadline and escalation.** As Rahul, open a ticket under **At risk** and escalate it. Esha accepts or returns it.
6. **Themes and export.** As Vikram, open **Insights** for this week's themes, then download every ticket from **Exports**.

## Project structure

```
backend/opsdesk/
  agent/, ai/            the assistant: LangGraph graph, nodes, playbooks, model adapters, evals
  cases/, routing/, sla/ tickets, routing with reasons, deadline clocks
  transactions/          the operations ledger: quotes, consent, approvals, execution, read-back
  travel/, supply/       bookings, disruptions, supplier conversations
  knowledge/, documents/ policy lookup, document reading
  insights/, exports/    themes, CSV and NDJSON exports, sync API
  iam/, platform/, core/ sign-in, tenancy, outbox and event relay, shared types
  seed/                  the synthetic demo world
web/src/
  app/                   public homepage, sign-in, layouts
  features/              ops (operations console), assist (assistant), travel (bookings, approvals)
  design/                design system components and tokens
e2e/                     Playwright journeys, smoke tests and the screen crawl
evals/scenarios/         45 assistant scenarios
contracts/               generated API, event and tool snapshots
infra/staging/           the staging server: Compose, Caddy, deploy script
planning/opsdesk/        product plan, engineering contract, redesign notes
```

Three workstreams share this repository and each owns its own paths: read [CLAUDE.md](CLAUDE.md) before changing anything.

## Limitations

- **Synthetic data only.** No real TBO bookings, agencies or tickets. How the assistant does on real messages is unmeasured.
- **Free-tier model.** Gemini's free tier limits requests per minute, so a busy demo can be refused; the assistant then says the run failed and offers a retry. Every call uses the fast model; no step asks for a larger one yet. The evals ran once per scenario, not the planned three times (pass^3). `evals/replay/` holds recordings generated from the scripted answers; the real ones are in `evals/replay-gemini/`.
- **Simulated integrations.** Bookings, payments and refunds come from a simulated provider that supports hotel cancellations and one kind of date change. Flight status and advisories are demo data. Supplier email recipients are recorded, but no email is sent.
- **Off by default.** Web research needs `OPSDESK_WEB_RESEARCH_ENABLED=true` and your own Brave Search key. Product links in Insights are references only; nothing is created in Jira. Scans are read only where Tesseract is installed.
- **Not built yet.** Change data capture to a warehouse, a scheduled archival job and automatic retention. The outbox and archive tables they would use exist.
- **One small server.** Staging is a single Lightsail instance with demo sign-in, not a production deployment.

## Roadmap

- pass^3 runs against Gemini, three attempts per scenario.
- Real adapters: TBO booking lookups and changes, supplier email in and out.
- Name corrections, room changes and wallet credits in the booking provider and the assistant, which would fix seven of the twelve failing scenarios.
- Archival and retention jobs, and a relay from the outbox to a warehouse.

## Credits

Built for TBO VoyageHack 4.0 by Varad Pandare, Sahvendra, Varsham Gupta, Suyog Gund, Nivesh Sakhare. AI coding assistants, Claude Code and OpenAI Codex, wrote much of the code under the team's direction; commits made with Claude Code carry a `Co-Authored-By` trailer.

Every library allows commercial use; most are MIT, Apache-2.0, BSD or ISC. [docs/THIRD_PARTY_LICENCES.md](docs/THIRD_PARTY_LICENCES.md) lists every package, and `make licences` rewrites it.

## Licence

Copyright © 2026 Varad Rajiv Pandare and the OpsDesk team. All rights reserved.

No licence is granted: you may not copy, modify, distribute or use this code, in whole or in part, without written permission. The open-source libraries it depends on remain under their own licences.
