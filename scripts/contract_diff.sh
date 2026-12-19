#!/usr/bin/env bash
# Fails when contracts/openapi/*.json contain breaking changes vs BASE without the 'contract-change' approval (scripts/approvals.sh).
set -euo pipefail
BASE="${1:-origin/main}"
LABELS="${LABELS:-[]}"
IMAGE="${OASDIFF_IMAGE:-tufin/oasdiff:latest}"   # pin a version tag at bootstrap
tmp="$(mktemp -d)"
breaking=0
shopt -s nullglob
for spec in contracts/openapi/*.json; do
  name="$(basename "$spec")"
  git cat-file -e "$BASE:$spec" 2>/dev/null || { echo "contract: new spec $spec (additive)"; continue; }
  git show "$BASE:$spec" > "$tmp/base-$name"
  cp "$spec" "$tmp/rev-$name"
  if ! docker run --rm -v "$tmp:/specs" "$IMAGE" breaking "/specs/base-$name" "/specs/rev-$name" --fail-on ERR; then
    echo "contract: breaking change detected in $spec"
    breaking=1
  fi
done
if [ "$breaking" = 1 ]; then
  if printf '%s' "$LABELS" | grep -q '"contract-change"'; then
    echo "contract: breaking change acknowledged by approval 'contract-change'."
    exit 0
  fi
  echo "contract: make the change additive, or open a CCR and add the commit trailer 'Approved: contract-change' (contract §19)."
  exit 1
fi
echo "contract: no breaking changes."
