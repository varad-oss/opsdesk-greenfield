#!/usr/bin/env bash
# The Integration Owner's approvals for this change, as a JSON list: contract-change, cross-ownership-approved.
# They are commit trailers, e.g. `git commit --trailer "Approved: contract-change"`, on commits not yet on main.
set -euo pipefail
git log --format='%(trailers:key=Approved,valueonly)' origin/main..HEAD | jq -Rnc '[inputs | select(length > 0)]'
