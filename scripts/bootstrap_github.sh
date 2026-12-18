#!/usr/bin/env bash
# Run by the repository owner after the bootstrap commit is on main.
# Usage: scripts/bootstrap_github.sh <owner> <repo> <m1-login> <m2-login> <m3-login> <A|B>
#   A = separate GitHub accounts · B = one shared account. Neither needs an approval (repository owner, 2026-12-18)
set -euo pipefail
OWNER="$1"; REPO="$2"; M1="$3"; M2="$4"; M3="$5"; CASE="${6:-A}"
R="$OWNER/$REPO"

echo "== CODEOWNERS logins"
sed -i.bak -e "s/@M1_LOGIN/@$M1/g" -e "s/@M2_LOGIN/@$M2/g" -e "s/@M3_LOGIN/@$M3/g" .github/CODEOWNERS && rm .github/CODEOWNERS.bak
echo "   commit and PR this change from feature/ops-platform after protection is on"

echo "== repository settings"
gh api -X PATCH "repos/$R" -F allow_merge_commit=true -F allow_squash_merge=false -F allow_rebase_merge=false \
  -F allow_auto_merge=false -F delete_branch_on_merge=false -F has_issues=true -F has_projects=true >/dev/null

echo "== labels"
while IFS='|' read -r name color desc; do
  [ -z "$name" ] && continue
  gh label create "$name" --repo "$R" --color "$color" --description "$desc" --force >/dev/null
done <<'LABELS'
ws:agent-core|1F6FEB|Machine 1 — Agent Core
ws:ops-platform|8250DF|Machine 2 — Ops Platform
ws:travel-domain|1A7F37|Machine 3 — Travel Domain
type:feature|0E8A16|Backlog item
type:bug|D73A4A|Defect
type:contract-change|B60205|Breaking contract change request (CCR)
type:dep-request|FBCA04|Dependency request to M2
type:integration|5319E7|Integration failure or task
type:chore|C5DEF5|Housekeeping
priority:p0|B60205|Demo-critical
priority:p1|D93F0B|Important
priority:p2|FEF2C0|Nice to have
status:blocked|000000|Blocked — see comment
contract-change|B60205|PR contains a breaking contract diff
contract-additive|0E8A16|PR adds to a contract
cross-ownership-approved|5319E7|IO approved edits outside owned paths
LABELS

echo "== milestones"
ms() { gh api "repos/$R/milestones" -f title="$1" -f due_on="$2" -f description="$3" >/dev/null 2>&1 || echo "   (exists) $1"; }
ms "I0 Skeleton"         "2026-12-16T14:30:00Z" "Walking skeleton + Contract Freeze v1 (20:00 IST)"
ms "I1 Thin slice"       "2026-12-17T16:30:00Z" "Message → agent → quote → consent → execute → verify → ticket"
ms "I2 Flagship"         "2026-12-19T16:30:00Z" "Flagship happy path with real model; journeys A, B, D; Freeze v2"
ms "I3 Feature complete" "2026-12-21T16:30:00Z" "All journeys + documents + handoff + evals; feature freeze"
ms "RC1 Prototype"       "2026-12-23T12:30:00Z" "Staging, demo video, README, tag v1.0-prototype"
ms "Finale"              "2027-01-07T12:30:00Z" "Finale hardening"

echo "== branch protection ($CASE)"
if [ "$CASE" = "B" ]; then P=infra/github/branch-protection-main-shared-account.json; else P=infra/github/branch-protection-main.json; fi
gh api -X PUT "repos/$R/branches/main/protection" --input "$P" >/dev/null
gh api -X POST "repos/$R/rulesets" --input infra/github/ruleset-workstream-branches.json >/dev/null || echo "   ruleset exists?"
gh api -X POST "repos/$R/rulesets" --input infra/github/ruleset-pr-snapshots.json >/dev/null || echo "   ruleset exists?"

echo "== integration status issue"
num=$(gh issue create --repo "$R" --title "Integration status" --label type:integration \
  --body "Pinned. The Integration Owner posts after every merge window: merged PRs, main status, failing checks, next merges, blockers." | sed 's#.*/##')
gh issue pin "$num" --repo "$R" || true

echo "== done. Verify:"
gh api "repos/$R/branches/main/protection" --jq '{checks: .required_status_checks.contexts, approvals: .required_pull_request_reviews.required_approving_review_count, admins: .enforce_admins.enabled}'
