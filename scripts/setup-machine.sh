#!/usr/bin/env bash
# Prepares a clone for one workstream. Safe to run again.
# Usage: scripts/setup-machine.sh <agent-core|ops-platform|travel-domain>
set -euo pipefail
ws="${1:-}"
case "$ws" in
  agent-core|ops-platform|travel-domain) ;;
  *) echo "usage: scripts/setup-machine.sh <agent-core|ops-platform|travel-domain>" >&2; exit 1 ;;
esac
cd "$(git rev-parse --show-toplevel)"

missing=()
for tool in git gh uv node npm docker jq; do command -v "$tool" >/dev/null || missing+=("$tool"); done
if [ "${#missing[@]}" -gt 0 ]; then
  echo "Install these first (setup guide, section 1): ${missing[*]}" >&2; exit 1
fi
docker info >/dev/null 2>&1 || { echo "Start Docker, then run this again." >&2; exit 1; }
[ "$(node -p 'process.versions.node.split(".")[0]')" -ge 24 ] || { echo "Node 24 or newer is needed." >&2; exit 1; }

git config opsdesk.workstream "$ws"
git config core.hooksPath scripts/git-hooks
git config pull.rebase false

# M1 and M3 merge their own pull requests on GitHub; Claude on those machines does not merge.
if [ "$ws" != ops-platform ]; then
  settings=.claude/settings.local.json
  [ -f "$settings" ] || echo '{}' > "$settings"
  updated="$(jq '.permissions.deny = ((.permissions.deny // []) + ["Bash(gh pr merge:*)"] | unique)' "$settings")"
  printf '%s\n' "$updated" > "$settings"
fi

[ -f .env ] || cp .env.example .env
(cd backend && uv sync)
if [ -f web/package-lock.json ]; then (cd web && npm ci); fi
make db-up migrate seed
echo "Ready for $ws. Next: make check-$ws"
