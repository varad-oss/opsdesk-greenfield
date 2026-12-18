# GitHub and repository templates (installed by M2 at bootstrap)

| Template here | Install to | Notes |
|---|---|---|
| `workflows/ci.yml` | `.github/workflows/ci.yml` | required checks: backend, migrations, contracts, frontend, ownership, clean-room, security (+ e2e from I1) |
| `workflows/guard-main.yml` | `.github/workflows/guard-main.yml` | alerts on any commit reaching `main` without a PR |
| `PULL_REQUEST_TEMPLATE.md` | `.github/PULL_REQUEST_TEMPLATE.md` | |
| `ISSUE_TEMPLATE/*` | `.github/ISSUE_TEMPLATE/` | task, contract change (CCR), dependency request, integration failure |
| `CODEOWNERS` | `.github/CODEOWNERS` | `bootstrap_github.sh` replaces `@M1_LOGIN` etc. with real logins |
| `ownership.yaml` | `ownership.yaml` (repo root) | read by `scripts/check_ownership.py` |
| `scripts/check_ownership.py` | `scripts/check_ownership.py` | |
| `scripts/clean_room_check.sh`, `scripts/clean_room_denylist.txt` | `scripts/` | |
| `scripts/contract_diff.sh` | `scripts/` | breaking-change detection with oasdiff |
| `scripts/git-hooks/pre-push` | `scripts/git-hooks/pre-push` (chmod +x) | enabled with `git config core.hooksPath scripts/git-hooks` |
| `scripts/bootstrap_github.sh` | `scripts/bootstrap_github.sh` | labels, milestones, CODEOWNERS logins, protection, pinned issue |
| `scripts/create_issues.py` | `scripts/create_issues.py` | one issue per row of `06_TASK_BACKLOG.md` |
| `scripts/check_alembic_heads.py` | `scripts/check_alembic_heads.py` | used by the `migrations` CI job |
| `infra/*.json` | `infra/github/` | branch protection (two variants) and rulesets |
| `CLAUDE.md` | `CLAUDE.md` (repo root) | read automatically by Claude Code |
| `claude-settings.json` | `.claude/settings.json` | shared deny rules; `setup-machine.sh` adds `.claude/settings.local.json` per machine |
