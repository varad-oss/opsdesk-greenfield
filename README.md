# OpsDesk

A travel operations desk for TBO VoyageHack 4.0 (OpsDesk problem statement). Agencies raise requests by ticket or
through an assistant, TBO staff work them in one place, and hotels answer from their own portal.

All companies, people, bookings and payments are synthetic. No real booking system, airline or payment provider is
connected.

**Status:** in development. See [what is simulated or missing](#what-is-simulated-or-missing) and
[planning/status](planning/status).

## Run it

A staging copy runs at **https://opsdesk-tbo.duckdns.org**. Its front page explains the product; **Explore the demo** leads
to the sign-in page and the demo users below. Each deploy reloads the demo world, and the assistant uses its scripted model
there. See [infra/staging](infra/staging/README.md).

To run it yourself, you need Docker, [uv](https://docs.astral.sh/uv/) and Node 24 or newer.

```bash
cp .env.example .env
(cd backend && uv sync) && (cd web && npm ci)
make dev
```

Open http://localhost:5173, choose **Explore the demo**, then a demo user. The API documentation is at http://localhost:8000/api/v1/docs.
No model key is needed. The first seed (`make dev`) downloads a small open text model from Hugging Face; set
`OPSDESK_EMBEDDINGS=hash` in `.env` beforehand to work offline with simpler matching.

`make help` lists every command, and `make demo-reset` reloads the demo data. People who work on the project run
`scripts/setup-machine.sh <workstream>` instead of the first two lines. It also needs `gh` and `jq`.

## Demo users

The sign-in page (`/login`) has a button for each, grouped by where they work. The password is `opsdesk-demo`.
The frontend design, research and QA notes are in [planning/opsdesk/ui-redesign](planning/opsdesk/ui-redesign).

| User | Role | Sees |
|---|---|---|
| Priya, Arjun, Layla, Wei | Agency (Mumbai, Bengaluru, Dubai, Singapore) | Their own agency's tickets and bookings, and the assistant |
| Anita, Omar | Operations, Middle East | All tickets. Omar starts offline, so routing skips him |
| Rahul, Mei, Kiran | Operations: India, Southeast Asia, finance desk | All tickets |
| Esha, Vikram | Escalation manager, operations lead | Also the overview, escalations, approvals and insights |
| Admin | Administrator | Everything staff see |
| Azure Creek, Lotus Bay | Hotels in Dubai and Phuket | Only conversations they are part of |

## Five things to try

Each is also a browser test in [e2e/journeys](e2e/journeys).

1. **Linked requests.** As Priya, raise a refund ticket for `TBOH-415907`. Staff see the earlier tickets about the same
   booking next to it.
2. **Routing with a reason.** As Layla, raise an urgent ticket for `TBOH-430115`. It goes to Anita, and the ticket says why.
3. **Supplier conversation.** As Anita, open a conversation with Lotus Bay on a ticket, then reassign the ticket. The
   hotel stays in the conversation and the agency never sees it.
4. **Deadline and escalation.** As Rahul, open a ticket under **At risk** and escalate it. Esha accepts or returns it.
5. **Themes and export.** As Vikram, open **Insights** for this week's themes, then download every ticket from **Exports**.

## How it works

```mermaid
flowchart LR
  subgraph web[Web app · React]
    agency[Agency portal]
    ops[Operations console]
    supplier[Supplier portal]
  end
  subgraph api[API · FastAPI, one process]
    tickets[Tickets, routing, SLA,<br/>insights, exports]
    agent[Assistant · LangGraph]
    travel[Bookings, operations ledger,<br/>supplier conversations]
    jobs[Event relay and jobs]
  end
  db[(Postgres + pgvector)]
  model[Model: scripted by default,<br/>or your own key]
  web -->|REST| api
  jobs -->|live events| web
  api --> db
  agent --> model
```

- **One backend, separate modules.** A module calls another only through its `public.py`, and CI checks the imports.
- **Agencies are kept apart twice.** The code filters by agency, and Postgres row-level security refuses the rest.
- **Changes and events are saved together.** A relay then updates open screens, notifies people and starts jobs. A
  failed delivery is tried again, so an event can arrive twice.
- **The assistant cannot spend money by itself.** Cancellations and date changes go through a ledger: a quote, the
  user's consent to that exact quote, then the booking is read back to check the result.

## Find your way around

| Path | What it holds |
|---|---|
| `backend/opsdesk/<module>/` | One package per module, each with a README naming its owner |
| `backend/opsdesk/core/` | Shared types: errors, money, time, tenancy, events, agent tools |
| `web/src/features/` | `ops`, `assist` and `travel` screens |
| `evals/` | 45 assistant test scenarios and 85 replay recordings. CI runs `python -m opsdesk.agent.evals --mode scripted` |
| `contracts/` | Generated API, event and tool snapshots, and notes on contract changes |
| `planning/opsdesk/` | Product plan and the [engineering contract](planning/opsdesk/parallel-development/01_SHARED_ENGINEERING_CONTRACTS.md) |

Read [CLAUDE.md](CLAUDE.md) before changing anything: three workstreams share this repository and each owns its own paths.
The full design is in `planning/opsdesk/`.

## Getting data out

| Need | How |
|---|---|
| A file of every ticket | **Exports** in the app, or `GET /api/v1/exports/tickets.csv` and `.ndjson`, with the same filters as `/tickets` |
| A copy that stays up to date | `GET /api/v1/tickets?updated_since=…&sort=updated_at`, then follow `next_cursor` |

Exports have no row limit. The server reads from a database cursor and sends 2,000 rows at a time, so a larger file does
not need more memory. 60,008 tickets took about 0.9 s in either format on a laptop (Apple silicon, database in Docker).
Run `make archive` to add 60,000 archived tickets and try it.

**What is not built yet, and how it would work:**

- **Change data capture.** Every change already writes an event to `platform.outbox_event` in the same transaction. A
  relay to a webhook, or Debezium reading that table, would feed a warehouse in near real time.
- **Archival.** `cases.ticket_archive` exists and exports read it along with the live table. Today only `make archive`
  fills it. A scheduled job would move tickets closed more than 18 months ago.
- **Retention.** The plan is to delete documents 30 days after a case closes and keep the audit log for 7 years.
  Nothing is deleted automatically today.

## What is simulated or missing

| Part | Today |
|---|---|
| Bookings, payments, refunds | A simulated provider with a few demo bookings. It supports hotel cancellations and one kind of date change |
| Flight status and travel advisories | Demo data |
| Suppliers | They answer in the portal. Email recipients are recorded, but no email is sent |
| AI model | Scripted answers written for the demo. To use a real model, set `OPSDESK_MODEL_PROVIDER` (`anthropic` or `openai_compat`), your key and the model ids in `OPSDESK_MODEL_FAST`, `OPSDESK_MODEL_SMART` and `OPSDESK_MODEL_VISION`. Full runs against one are still to be done |
| Replay recordings | `evals/replay/` is made from the scripted answers, not recorded from a real model |
| Web research | Off by default. It needs `OPSDESK_WEB_RESEARCH_ENABLED=true` and your own Brave Search key in `OPSDESK_BRAVE_SEARCH_API_KEY` |
| Product links in Insights | A reference only. Nothing is created in Jira |
| Scanned documents | Read only where Tesseract is installed, as in the container image. Unlocked PDFs up to 10 MiB and 12 pages can be read directly when they contain usable text. Scans require Tesseract |

## Licences

Every library allows commercial use. Most are MIT, Apache-2.0, BSD or ISC. The main ones:

| Used for | Library | Licence |
|---|---|---|
| API | FastAPI, Pydantic, SQLAlchemy, Alembic | MIT |
| Database | PostgreSQL, pgvector | PostgreSQL |
| Database driver | psycopg, used unmodified | LGPL-3.0 |
| Scan reading | Tesseract | Apache-2.0 |
| Assistant | LangGraph | MIT |
| Model clients | Anthropic and OpenAI | Apache-2.0 |
| Text matching | fastembed, `bge-small-en-v1.5` | Apache-2.0, MIT |
| Web app | React, React Router, TanStack Query, Radix UI, Tailwind CSS | MIT |
| Icons and font | Lucide, Inter | ISC, OFL-1.1 |

[docs/THIRD_PARTY_LICENCES.md](docs/THIRD_PARTY_LICENCES.md) lists every package. `make licences` rewrites it.

**This project's own code** is all rights reserved. No licence is granted to copy, change, distribute or use it without
written permission.

## AI assistance

AI coding assistants wrote much of this project under the team's direction: Claude Code and OpenAI Codex. Commits made
with Claude Code carry a `Co-Authored-By` trailer.
