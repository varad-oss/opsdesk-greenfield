#!/bin/bash
# Runs once, when the database volume is created. The password comes from the server's .env file.
set -euo pipefail
psql -v ON_ERROR_STOP=1 -U opsdesk_owner -d opsdesk -v pw="$APP_DB_PASSWORD" <<'SQL'
CREATE ROLE opsdesk_app LOGIN PASSWORD :'pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
SQL
