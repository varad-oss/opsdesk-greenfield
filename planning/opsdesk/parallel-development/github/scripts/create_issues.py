#!/usr/bin/env python3
"""Create one GitHub issue per backlog row in planning/opsdesk/parallel-development/06_TASK_BACKLOG.md.

Usage: scripts/create_issues.py [--repo varad-oss/opsdesk-greenfield] [--machine M1] [--dry-run]
Skips rows whose "[Mx-NN]" title already exists. Requires an authenticated `gh`.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess

BACKLOG = "planning/opsdesk/parallel-development/06_TASK_BACKLOG.md"
LABEL = {"M1": "ws:agent-core", "M2": "ws:ops-platform", "M3": "ws:travel-domain"}


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=True).stdout


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=None)
    ap.add_argument("--machine", choices=["M1", "M2", "M3"])
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    repo = ["--repo", a.repo] if a.repo else []

    existing = {i["title"].split("]")[0] + "]" for i in json.loads(
        gh("issue", "list", *repo, "--state", "all", "--limit", "500", "--json", "title"))}
    for line in open(BACKLOG, encoding="utf-8"):
        if not re.match(r"^\| M[123]-\d\d \| M[123] ", line):
            continue
        iid, mx, ms, prio, item, accept, deps = [c.strip() for c in line.strip().strip("|").split("|")]
        if a.machine and mx != a.machine:
            continue
        title = f"[{iid}] {item}"
        if f"[{iid}]" in existing:
            print("exists:", title)
            continue
        body = (f"**Backlog ID:** {iid} · **Machine:** {mx} · **Milestone:** {ms} · **Priority:** {prio}\n\n"
                f"### Acceptance criteria\n- [ ] " + accept.replace("; ", "\n- [ ] ") +
                f"\n\n### Dependencies\n{deps if deps != '—' else 'none'}\n\n"
                f"Source: `{BACKLOG}` and the machine prompt.")
        cmd = ["issue", "create", *repo, "--title", title, "--body", body, "--label",
               f"{LABEL[mx]},type:feature,priority:{prio.lower()}", "--milestone", ms]
        print(("DRY " if a.dry_run else "") + "create:", title)
        if not a.dry_run:
            gh(*cmd)


if __name__ == "__main__":
    main()
