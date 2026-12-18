# OpsDesk

An agent-centred travel operations desk for TBO VoyageHack 4.0 (OpsDesk problem statement). All data is synthetic.

**Status:** skeleton. The app starts, modules are wired together and contracts are exported. Features are not built yet.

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

## AI assistance

AI coding assistants (Claude Code) are used to build this project. Commits made with one carry a `Co-Authored-By` trailer.
