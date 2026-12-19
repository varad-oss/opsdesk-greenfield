# OpsDesk

An agent-centred travel operations desk for TBO VoyageHack 4.0 (OpsDesk problem statement). All data is synthetic.

**Status:** in development. [planning/status](planning/status) lists what each workstream has finished.

## Run it

You need Docker, [uv](https://docs.astral.sh/uv/), Node 24+, `gh` and `jq`.

```bash
scripts/setup-machine.sh ops-platform   # or agent-core, travel-domain
make dev
```

- Web app: http://localhost:5173
- API: http://localhost:8000/api/v1/docs

`make help` lists every command. `make bootstrap-check` runs the main CI checks locally.

## Find your way around

| Path | What it holds |
|---|---|
| `backend/opsdesk/<module>/` | One package per module, each with a README naming its owner |
| `backend/opsdesk/core/` | Shared types: errors, money, time, tenancy, events, agent tools |
| `web/src/features/` | `ops`, `assist` and `travel` screens |
| `contracts/` | Generated API, event and tool snapshots, and notes on contract changes |
| `planning/opsdesk/` | Product plan and the [engineering contract](planning/opsdesk/parallel-development/01_SHARED_ENGINEERING_CONTRACTS.md) |

Read [CLAUDE.md](CLAUDE.md) before changing anything: three workstreams share this repository and each owns its own paths.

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

## AI assistance

AI coding assistants (Claude Code) are used to build this project. Commits made with one carry a `Co-Authored-By` trailer.
