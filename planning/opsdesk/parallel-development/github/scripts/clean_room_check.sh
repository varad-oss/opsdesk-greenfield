#!/usr/bin/env bash
# Tripwire for the clean-room rule (contract §0, §17.4). Not proof — the PR declaration is the real control.
set -euo pipefail
BASE="${1:-origin/main}"
DENY="scripts/clean_room_denylist.txt"
added="$(git diff --unified=0 "$BASE"...HEAD -- . \
  ':(exclude)planning/**' ':(exclude)docs/adr/**' ':(exclude).github/**' ':(exclude)CLAUDE.md' ':(exclude)README.md' \
  ':(exclude)scripts/clean_room_check.sh' ':(exclude)scripts/clean_room_denylist.txt' \
  | grep '^+' | grep -v '^+++' || true)"
fail=0
while IFS= read -r term || [ -n "$term" ]; do
  case "$term" in ''|'#'*) continue ;; esac
  if printf '%s\n' "$added" | grep -qiF -- "$term"; then
    echo "clean-room: added lines contain denylisted term: $term"
    fail=1
  fi
done < "$DENY"
# The old prototype's distinctive top-level layout must not reappear (extend as needed).
for p in "backend/app/routes.py" "backend/app/public_proof.py"; do
  if git diff --name-only --diff-filter=A "$BASE"...HEAD | grep -qx "$p"; then
    echo "clean-room: file path from the old prototype layout added: $p"; fail=1
  fi
done
[ "$fail" = 0 ] && echo "clean-room: OK"
exit "$fail"
