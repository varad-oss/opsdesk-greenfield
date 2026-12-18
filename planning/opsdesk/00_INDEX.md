# OpsDesk planning pack — index (15 Dec 2026)

Greenfield, agent-centred OpsDesk for TBO VoyageHack 4.0, built by three Claude Code machines in one central repository. This pack is committed to the new repository at bootstrap under `planning/opsdesk/`.

## Read this first

| If you are… | Read |
|---|---|
| Anyone, 5 minutes | `01_EXECUTIVE_SUMMARY.md` |
| The repository owner (D0) | `parallel-development/05_GITHUB_SETUP_AND_COMMANDS.md` §2 |
| Operating Machine 1 / 2 / 3 | paste `parallel-development/02_…`, `03_…` or `04_MACHINE_*_IMPLEMENTATION_PROMPT.md` into Claude Code; keep `00_PARALLEL_DEVELOPMENT_COORDINATION.md` open |
| The Integration Owner (M2) | `00`, `05`, `06_TASK_BACKLOG.md`, `21` |
| Preparing the deck/demo | `03`, `07`, `19` |

## Authority

1. `parallel-development/01_SHARED_ENGINEERING_CONTRACTS.md` — **authoritative** for names, shapes, ownership and states. Changes only through its §19.
2. `parallel-development/00_PARALLEL_DEVELOPMENT_COORDINATION.md` — authoritative for process.
3. `20_GREENFIELD_PRODUCT_AND_AGENT_ARCHITECTURE.md` — authoritative for design intent.
4. Everything else explains, plans or argues.

## Contents

| File | Brief section | Purpose |
|---|---|---|
| `01_EXECUTIVE_SUMMARY.md` | §8 (regenerate) | decision, product, case, plan |
| `02_PS_TRACEABILITY_MATRIX.md` | §8 (keep intact) | official matrix unchanged + greenfield mapping |
| `03_PRODUCT_STRATEGY.md` | §8 (regenerate) | users, value, positioning, impact model, adoption |
| `04_SYSTEM_ARCHITECTURE.md` | §8 (regenerate) | one-screen architecture, deployment, scale path |
| `05_IMPLEMENTATION_ROADMAP.md` | §7, §8 | recomputed scope, critical path, gates, de-scope ladder |
| `06_RISK_ASSESSMENT.md` | §8 (regenerate) | risk register |
| `07_DEMO_STRATEGY.md` | §8 (regenerate) | video script, finale, 10-slide deck, fallbacks, Q&A |
| `18_RESEARCH_COMPARISON_AND_GAP_ANALYSIS.md` | §4, §8.1 | corrections, competitor capabilities, TBO coordination, gaps |
| `19_VOYAGEHACK_WINNERS_AND_FINALISTS_ANALYSIS.md` | §3, §8.2 | winners and finalists 2024–2026, case studies, lessons |
| `20_GREENFIELD_PRODUCT_AND_AGENT_ARCHITECTURE.md` | §1, §2, §8.3 | product and agent design, safety, platform |
| `21_THREE_MACHINE_PARALLEL_DEVELOPMENT_PLAN.md` | §5, §7, §8.4 | workstreams, balance, dependencies, milestones |
| `22_FINAL_CRITICAL_REVIEW.md` | §9 | multi-perspective review, revisions, limitations |
| `parallel-development/00_PARALLEL_DEVELOPMENT_COORDINATION.md` | §5, §6 | roles, branches, PRs, freezes, conflicts, recovery, tracking, session protocol |
| `parallel-development/01_SHARED_ENGINEERING_CONTRACTS.md` | §5 | the common engineering contract |
| `parallel-development/02/03/04_MACHINE_*_IMPLEMENTATION_PROMPT.md` | §5 | the three self-contained Claude Code prompts |
| `parallel-development/05_GITHUB_SETUP_AND_COMMANDS.md` | §6 | exact commands for owner, bootstrap, each machine, IO |
| `parallel-development/06_TASK_BACKLOG.md` | §6 | 61 backlog items (generated from the prompts) |
| `parallel-development/github/` | §6 | CI workflow, guard workflow, PR and issue templates, CODEOWNERS, ownership map, scripts, protection JSON, CLAUDE.md, Claude Code settings |

Numbering note: the first brief's numbered document list was not visible (that brief arrived truncated), so the regenerated core documents are numbered 01–07 here; documents 18–22 follow the current brief's numbering.

## Superseded

- The 14–15 Dec Claude Doc blueprint sections that recommended extending the prototype or porting team code, and its "Agent slice plan" tab.
- The four-machine plan (brief of 15 Dec 18:46).
- Any instruction anywhere to reuse prototype, trustdesk-agent, agentwal or ai-finance-controller code.
