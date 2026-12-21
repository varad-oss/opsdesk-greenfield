#!/bin/bash
# Runs on the server from /opt/opsdesk: starts the given image, migrates, and reloads the demo world.
# Usage: OPSDESK_IMAGE=ghcr.io/owner/repo:tag bash deploy.sh
set -euo pipefail
cd "$(dirname "$0")"
export OPSDESK_IMAGE="${OPSDESK_IMAGE:?image}"
compose() { docker compose --env-file .env -f compose.yml "$@"; }
[ -n "${SKIP_PULL:-}" ] || compose pull -q app  # SKIP_PULL: an image built on this machine
compose up -d --wait db
compose run --rm --no-deps app alembic upgrade heads
compose run --rm --no-deps app sh -c \
  'python -m opsdesk.iam.demo_users && python -m opsdesk.seed --scenario flagship && python -m opsdesk.cases.demo_tickets'
compose up -d --wait --remove-orphans
docker image prune -f >/dev/null
echo "Deployed $OPSDESK_IMAGE"
