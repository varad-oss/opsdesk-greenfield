#!/usr/bin/env bash
# Prints Markdown licence tables from the installed, locked dependencies: make licences
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
printf '### Python packages\n\n| Package | Version | Licence |\n|---|---|---|\n'
(cd backend && uv run python - <<'PY'
from importlib.metadata import distributions

rows = {}
for dist in distributions():
    meta = dist.metadata
    licence = meta.get("License-Expression") or ", ".join(
        c.split(" :: ")[-1] for c in meta.get_all("Classifier") or [] if c.startswith("License ::")
    )
    licence = licence or (meta.get("License") or "").strip().split("\n")[0][:60]
    if not licence:  # some packages only ship the licence text, whose first line names it
        texts = [f for f in dist.files or [] if f.name.upper().startswith("LICENSE")]
        licence = texts[0].read_text().strip().split("\n")[0][:60] if texts else "see package"
    rows[meta["Name"].lower()] = (meta["Name"], dist.version, licence.replace("|", "/"))
for name, version, licence in (rows[k] for k in sorted(rows) if k != "opsdesk"):
    print(f"| {name} | {version} | {licence} |")
PY
)
printf '\n### npm packages\n\n| Package | Version | Licence |\n|---|---|---|\n'
jq -r '.packages | to_entries[] | select(.key != "") |
  "| \(.key | sub(".*node_modules/"; "")) | \(.value.version) | \(.value.license // "see package") |"' \
  web/package-lock.json | sort -u
