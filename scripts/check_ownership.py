#!/usr/bin/env python3
"""Fail a change to files owned by another workstream (see ownership.yaml).

Usage: check_ownership.py --base origin/main --head-ref pr/travel-domain/i1-ledger [--labels '["x"]']
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import subprocess
import sys

import yaml


def owner_of(path: str, cfg: dict) -> str:
    for ws, spec in cfg["workstreams"].items():
        if any(fnmatch.fnmatch(path, pattern) for pattern in spec.get("paths", [])):
            return ws
    return next(ws for ws, spec in cfg["workstreams"].items() if spec.get("default"))


def workstream_from_ref(ref: str, cfg: dict) -> str | None:
    for prefix in ("feature/", "pr/"):
        if ref.startswith(prefix):
            ws = ref[len(prefix):].split("/")[0]
            return ws if ws in cfg["workstreams"] else None
    if any(ref.startswith(p) for p in cfg.get("integration_owner_branch_prefixes", [])):
        return "__integration_owner__"
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--head-ref", required=True)
    ap.add_argument("--labels", default="[]")
    ap.add_argument("--config", default="ownership.yaml")
    args = ap.parse_args()

    with open(args.config, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    labels = set(json.loads(args.labels or "[]"))
    ws = workstream_from_ref(args.head_ref, cfg)
    if ws is None:
        print(f"ownership: unknown branch '{args.head_ref}'. Use feature/<ws>, pr/<ws>/<slug>, fix/<slug> or revert/<slug>.")
        return 1
    if ws == "__integration_owner__":
        print("ownership: Integration Owner branch — all paths allowed.")
        return 0

    diff = subprocess.run(
        ["git", "diff", "--name-status", "--no-renames", f"{args.base}...HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout
    violations = []
    for line in diff.splitlines():
        status, path = line.split("\t", 1)
        if status == "A" and any(fnmatch.fnmatch(path, p) for p in cfg.get("shared_new_files", [])):
            continue
        owner = owner_of(path, cfg)
        if owner != ws:
            violations.append(f"  {status}  {path}   (owner: {owner})")

    if not violations:
        print(f"ownership: OK — all changes belong to '{ws}'.")
        return 0
    print(f"ownership: workstream '{ws}' changed files it does not own:")
    print("\n".join(violations))
    if "cross-ownership-approved" in labels:
        print("ownership: allowed by approval 'cross-ownership-approved'.")
        return 0
    print("Request the change from the owner through an issue, or ask the Integration Owner to approve the commit trailer 'Approved: cross-ownership-approved'.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
