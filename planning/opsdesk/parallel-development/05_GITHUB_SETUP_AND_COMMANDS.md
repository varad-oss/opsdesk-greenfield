# 05 — GitHub Setup and Exact Commands

All commands assume macOS or Linux (on Windows use WSL2 Ubuntu). Replace the values in this block once; every command below uses them.

```bash
export OWNER=varad-oss
export REPO=opsdesk-greenfield
export URL_HTTPS=https://github.com/$OWNER/$REPO.git
export URL_SSH=git@github.com:$OWNER/$REPO.git
```

Branch per machine: M1 `feature/agent-core` · M2 `feature/ops-platform` · M3 `feature/travel-domain`.

---

## 1. Prerequisites (every machine)

```bash
# macOS (Homebrew)
brew install git gh uv node@24 jq
brew install --cask docker            # start Docker Desktop once

# Ubuntu / WSL2
sudo apt-get update && sudo apt-get install -y git jq curl ca-certificates
curl -LsSf https://astral.sh/uv/install.sh | sh
(type -p gh >/dev/null) || { sudo mkdir -p -m 755 /etc/apt/keyrings && \
  curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg | sudo tee /etc/apt/keyrings/githubcli-archive-keyring.gpg >/dev/null && \
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" | sudo tee /etc/apt/sources.list.d/github-cli.list >/dev/null && \
  sudo apt-get update && sudo apt-get install -y gh; }
# Node 24 LTS via nvm
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/master/install.sh | bash && . ~/.nvm/nvm.sh && nvm install 24
# Docker Engine: https://docs.docker.com/engine/install/ubuntu/

# verify
git --version && gh --version && uv --version && node --version && docker --version
uv python install 3.12
```

Claude Code is installed per Anthropic's instructions and signed in with that machine's Claude Pro account.

---

## 2. Repository owner (`varad-oss`) — once, on D0

### 2.1 Check the plan (branch protection on a private repo needs GitHub Pro)

```bash
gh auth login --hostname github.com --git-protocol https --web --scopes "repo,workflow,admin:repo_hook"
gh api user --jq '.login + " plan=" + .plan.name'
```

If the plan is `free`, activate GitHub Pro through the GitHub Student Developer Pack (education.github.com) before step 2.5, or use the fallback in `00` §13.

### 2.2 Create and configure the repository

```bash
gh repo create $OWNER/$REPO --private \
  --description "OpsDesk — agentic travel operations desk (TBO VoyageHack 4.0, greenfield build)" \
  --disable-wiki

gh api -X PATCH repos/$OWNER/$REPO \
  -F allow_merge_commit=true -F allow_squash_merge=false -F allow_rebase_merge=false \
  -F allow_auto_merge=false -F delete_branch_on_merge=false -F has_issues=true -F has_projects=true

# Dependabot alerts (free on private repos)
gh api -X PUT repos/$OWNER/$REPO/vulnerability-alerts
```

### 2.3 Collaborators

**Case A — different GitHub accounts (recommended).** On a personal-account repository collaborators always get write access; the owner keeps settings.

```bash
gh api -X PUT repos/$OWNER/$REPO/collaborators/<m1-github-login>
gh api -X PUT repos/$OWNER/$REPO/collaborators/<m3-github-login>
# (and M2's login if Varad does not operate M2)
```

Each invitee accepts:

```bash
gh api user/repository_invitations --jq '.[] | "\(.id) \(.repository.full_name)"'
gh api -X PATCH user/repository_invitations/<invitation-id>
```

**Case B — one shared GitHub account on all three machines.** No invitations. Every machine authenticates as the same account (§3). Consequences: PR approvals cannot be required (an author cannot approve their own PR), CODEOWNERS review requests do nothing, and GitHub shows every commit under one profile even if `user.name` differs. The PS says finalists are asked individually about what they built, so Case A is strongly preferred.

**Claude Code needs no GitHub identity of its own.** It runs `git` and `gh` as the machine's user with the credentials configured on that machine. Do not create bot accounts or invite "Claude".

### 2.4 Labels and milestones (after bootstrap the same commands live in `scripts/bootstrap_github.sh`)

```bash
for l in "ws:agent-core|1F6FEB|Machine 1 — Agent Core" "ws:ops-platform|8250DF|Machine 2 — Ops Platform" \
         "ws:travel-domain|1A7F37|Machine 3 — Travel Domain" "type:feature|0E8A16|" "type:bug|D73A4A|" \
         "type:contract-change|B60205|Breaking contract change (CCR)" "type:dep-request|FBCA04|Dependency request to M2" \
         "type:integration|5319E7|Integration failure or task" "type:chore|C5DEF5|" \
         "priority:p0|B60205|" "priority:p1|D93F0B|" "priority:p2|FEF2C0|" "status:blocked|000000|" \
         "contract-change|B60205|PR contains a breaking contract diff" "contract-additive|0E8A16|PR adds to a contract" \
         "cross-ownership-approved|5319E7|IO approved edits outside owned paths"; do
  IFS='|' read -r name color desc <<<"$l"; gh label create "$name" --repo $OWNER/$REPO --color "$color" --description "$desc" --force
done

ms() { gh api repos/$OWNER/$REPO/milestones -f title="$1" -f due_on="$2" -f description="$3" >/dev/null; }
ms "I0 Skeleton"          "2026-12-16T14:30:00Z" "Walking skeleton + Contract Freeze v1 (20:00 IST)"
ms "I1 Thin slice"        "2026-12-17T16:30:00Z" "Message → agent → quote → consent → execute → verify → ticket"
ms "I2 Flagship"          "2026-12-19T16:30:00Z" "Flagship happy path with real model; journeys A, B, D; Freeze v2"
ms "I3 Feature complete"  "2026-12-21T16:30:00Z" "All journeys + documents + handoff + evals; feature freeze"
ms "RC1 Prototype"        "2026-12-23T12:30:00Z" "Staging, demo video, README, tag v1.0-prototype"
ms "Finale"               "2027-01-07T12:30:00Z" "Finale hardening"
```

### 2.5 Branch protection (after the bootstrap commit is on `main`)

```bash
# Case A (separate accounts): require 1 approval
gh api -X PUT repos/$OWNER/$REPO/branches/main/protection --input infra/github/branch-protection-main.json
# Case B (shared account): use the variant with required_approving_review_count 0
gh api -X PUT repos/$OWNER/$REPO/branches/main/protection --input infra/github/branch-protection-main-shared-account.json

# No force-push or deletion on feature/*; no force-push on pr/** snapshots (they are deleted on merge)
gh api -X POST repos/$OWNER/$REPO/rulesets --input infra/github/ruleset-workstream-branches.json
gh api -X POST repos/$OWNER/$REPO/rulesets --input infra/github/ruleset-pr-snapshots.json

# All of §2.2–§2.5 plus the pinned issue in one go (after bootstrap; replace logins; A or B):
scripts/bootstrap_github.sh $OWNER $REPO <m1-login> <m2-login> <m3-login> A

# Verify
gh api repos/$OWNER/$REPO/branches/main/protection --jq '{checks: .required_status_checks.contexts, reviews: .required_pull_request_reviews.required_approving_review_count, admins: .enforce_admins.enabled}'
```

The `e2e` check is added to the required list at I1:

```bash
gh api -X POST repos/$OWNER/$REPO/branches/main/protection/required_status_checks/contexts --input - <<<'["e2e"]'
```

---

## 3. Authenticate each machine

### 3.1 Recommended: GitHub CLI over HTTPS

```bash
gh auth login --hostname github.com --git-protocol https --web --scopes "repo,workflow,read:org"
gh auth setup-git            # git uses gh as its credential helper
gh auth status               # must show: Logged in to github.com account <login>
```

`workflow` scope is required only for M2 (it pushes `.github/workflows/`), harmless elsewhere.

### 3.2 Alternative: SSH key (plus gh for PRs)

```bash
ssh-keygen -t ed25519 -C "opsdesk-$(hostname)" -f ~/.ssh/id_ed25519_opsdesk -N ""
gh auth login --hostname github.com --git-protocol ssh --web --scopes "repo,workflow,read:org,admin:public_key"
gh ssh-key add ~/.ssh/id_ed25519_opsdesk.pub --title "opsdesk $(hostname)"
cat >> ~/.ssh/config <<'EOF'
Host github.com
  IdentityFile ~/.ssh/id_ed25519_opsdesk
  IdentitiesOnly yes
EOF
ssh -T git@github.com        # "Hi <login>! You've successfully authenticated…"
```

Then clone with `$URL_SSH` instead of `$URL_HTTPS`.

---

## 4. Bootstrap (Machine 2 only, D0 09:30–12:00)

```bash
mkdir -p ~/code && cd ~/code
gh repo clone $OWNER/$REPO && cd $REPO        # empty repository
git switch -c main
# Claude Code on M2 now runs the bootstrap task from 03_MACHINE_2_IMPLEMENTATION_PROMPT.md §8.1 in two pushes:
# B1 (planning pack, templates, backend, infra, Makefile, scripts) then B2 (frontend shell, placeholders, e2e smoke).
# Repeat the commit/push below for B1 and for B2; tag only after B2.
make bootstrap-check                          # lint, typecheck, tests, migrations, contracts, frontend build — all green
git add -A
git commit -m "chore(repo): bootstrap OpsDesk greenfield skeleton and planning pack" \
  --trailer "Workstream: M2-ops-platform" --trailer "Co-Authored-By: Claude <noreply@anthropic.com>"
git config opsdesk.workstream ops-platform && git config core.hooksPath scripts/git-hooks
OPSDESK_BOOTSTRAP=1 git push -u origin main      # the only push to main the hook allows, before protection exists
git tag -a v0.0-bootstrap -m "Bootstrap skeleton" && git push origin v0.0-bootstrap
gh run watch --exit-status                     # CI on main must be green
```

Then the repository owner runs `scripts/bootstrap_github.sh` (§2.5), which applies §2.4–§2.5 and creates the pinned issue #1. If the script was not used, M2 creates the issue by hand:

```bash
gh issue create --title "Integration status" --label type:integration \
  --body "Pinned. IO posts after every merge window: merged PRs, main status, failing checks, next merges, blockers."
gh issue pin 1
```

---

## 5. Set up each machine (M1, M2, M3)

### 5.1 Clone, identity, hooks, branch

```bash
WS=agent-core          # M1: agent-core | M2: ops-platform | M3: travel-domain
mkdir -p ~/code && cd ~/code
gh repo clone $OWNER/$REPO && cd $REPO

git config user.name  "<Your Name>"
git config user.email "$(gh api user --jq '"\(.id)+\(.login)@users.noreply.github.com"')"
git config pull.rebase false
git config merge.conflictstyle zdiff3
git config opsdesk.workstream $WS
git config core.hooksPath scripts/git-hooks

# create your branch from the bootstrap tag the first time …
git fetch origin --tags
git switch -c feature/$WS v0.0-bootstrap && git push -u origin feature/$WS
# … or, if it already exists on GitHub:
git switch feature/$WS            # tracks origin/feature/$WS

scripts/setup-machine.sh $WS      # uv sync, npm ci, docker compose up db, migrate, seed, Claude settings
make check-$WS                    # must be green before you start
```

Case B (shared account): keep the same steps; set `user.name` to `"<Your Name> (M1)"` etc. so at least the commit author line identifies the machine.

### 5.2 Start Claude Code

```bash
cd ~/code/$REPO && claude
```

Paste your machine's prompt (`02`, `03` or `04`) as the first message. The prompt tells Claude Code to read `CLAUDE.md`, the contract and its status file first.

### 5.3 Sync procedure (start of every session; after any merge to `main`)

```bash
git switch feature/$WS
git fetch origin --prune --tags
git status -sb                                  # clean? ahead/behind?
git log --oneline HEAD..origin/main | head -30  # what landed on main
git merge origin/main                           # never rebase, never pull --rebase
make check-$WS
git push
ls -t contracts/changes/ | head                 # read new contract notes
```

---

## 6. Daily commands

### 6.1 Status

```bash
git status -sb
git branch -vv
git log --oneline --graph --decorate -15
gh pr status
gh issue list --label ws:$WS --state open
```

### 6.2 Commit (only your paths)

```bash
git add backend/opsdesk/transactions backend/tests/transactions      # explicit paths, never "git add -A" on a mixed tree
git diff --cached --stat
git commit -m "feat(transactions): bind consent to quote hash" \
  -m "Execute refuses stale or mismatched consent; tests for expiry and tier change." \
  --trailer "Workstream: M3-travel-domain" --trailer "Co-Authored-By: Claude <noreply@anthropic.com>"
```

### 6.3 Push, fetch, update

```bash
git push                                    # to origin/feature/$WS (upstream set in 5.1)
git fetch origin --prune
git merge origin/main                       # bring main into your branch
git pull                                    # only updates your branch from its own remote copy (if you also pushed from elsewhere)
```

### 6.4 Open a pull request (frozen snapshot, so you can keep pushing)

A branch can have only one open PR at a time, and new pushes would change a PR under review. So each PR is opened from a **snapshot branch** pointing at a commit on your workstream branch:

```bash
SLUG=i1-quote-consent-execute
git push origin HEAD:refs/heads/pr/$WS/$SLUG
cp .github/PULL_REQUEST_TEMPLATE.md /tmp/pr.md && $EDITOR /tmp/pr.md     # Claude Code fills it
gh pr create --base main --head pr/$WS/$SLUG \
  --title "[M3] I1: quote engine, consent binding, execute and verify" \
  --body-file /tmp/pr.md --label ws:$WS --milestone "I1 Thin slice"
gh pr checks --watch
```

Address review comments on your workstream branch, then move the snapshot forward:

```bash
git push origin HEAD:refs/heads/pr/$WS/$SLUG     # fast-forward; PR updates
```

### 6.5 Resolve merge conflicts (while merging `origin/main` into your branch)

```bash
git merge origin/main
git diff --name-only --diff-filter=U             # conflicted files
# files you own: edit to resolve, then
git add <file>
# files you do not own: keep main's version ("theirs" = origin/main in this merge)
git checkout --theirs -- <file> && git add <file>
# generated files: regenerate instead of editing
make contracts && git add contracts/ web/src/api/generated/
make check-$WS
git commit --no-edit                              # completes the merge
# give up and start again
git merge --abort
```

### 6.6 Switch branches and inspect other work

```bash
git switch feature/$WS                            # your working branch
git worktree add ../$REPO-main origin/main        # read main without leaving your branch
git worktree remove ../$REPO-main
gh pr checkout 14 --branch review/14              # look at someone's PR locally (in a worktree preferably)
git switch feature/$WS && git branch -D review/14
```

### 6.7 Issues

```bash
gh issue create --title "[M3] supplier autoresponder" --label ws:travel-domain,type:feature,priority:p1 --milestone "I2 Flagship" --body "…"
gh issue comment 23 --body "Progress: … Next: …"
gh issue edit 23 --add-label status:blocked && gh issue comment 23 --body "Blocked by #31 (contract field missing)"
gh issue create --title "CCR: add refund_ref to Operation" --label type:contract-change --body-file /tmp/ccr.md
```

---

## 7. Integration Owner commands (M2)

```bash
gh pr list --state open --json number,title,headRefName,author,mergeable --jq '.[] | "\(.number) \(.headRefName) \(.title)"'
gh pr view 14 --comments
gh pr diff 14 --name-only
gh pr checks 14 --watch

# local integration test of a PR merged with main, in a throwaway worktree
git fetch origin pull/14/head:review/14
git worktree add ../review-14 origin/main && cd ../review-14
git merge --no-ff --no-edit review/14 && make e2e
cd - && git worktree remove --force ../review-14 && git branch -D review/14

# approve (Case A) or record review (Case B)
gh pr review 14 --approve --body "IO-REVIEW: approved. Contract: additive. e2e: green locally."
gh pr comment 14 --body "IO-REVIEW: approved. Contract: additive. e2e: green locally."

# merge exactly the reviewed head with a merge commit; deletes the snapshot branch only
SHA=$(gh pr view 14 --json headRefOid --jq .headRefOid)
gh pr merge 14 --merge --delete-branch --match-head-commit $SHA

# after the merge window: verify main and tag a recovery point
git switch main && git pull --ff-only && make e2e
TAG=stable-$(date +%Y%m%d-%H%M) && git tag -a $TAG -m "e2e green" && git push origin $TAG
gh issue comment 1 --body "Merge window $(date '+%d %b %H:%M'): merged #12 #14; main green; tagged $TAG; next: …"
```

**Revert a merge that broke `main`:**

```bash
git switch main && git pull --ff-only
MERGE_SHA=$(git log --merges --format=%H --grep "Merge pull request #14" -1)
git switch -c revert/pr-14
git revert -m 1 $MERGE_SHA --no-edit
git push -u origin revert/pr-14
gh pr create --base main --head revert/pr-14 --title "[IO] Revert #14: e2e journey D failing" \
  --body "Reverts #14. Failure log: … Follow-up issue: #…" --label type:integration
```

**Hotfix:** `git switch -c fix/<slug> origin/main` → fix + test → PR `[IO] fix: …` → merge after checks. **Release:** `git tag -a v1.0-prototype -m "Prototype submission" && git push origin v1.0-prototype`.

---

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| `remote: error: GH006: Protected branch update failed` | you pushed to `main`; push to your branch and open a PR |
| `pre-push: refusing to push to feature/ops-platform from workstream travel-domain` | you are on the wrong branch: `git switch feature/$WS` |
| `refusing to allow an OAuth App to create or update workflow` | `gh auth refresh -s workflow` (M2 only) |
| CI `contracts` fails "snapshot out of date" | `make contracts` and commit the regenerated files of your module |
| CI `ownership` fails | move the change to the owner via an issue, or ask the IO for `cross-ownership-approved` |
| `alembic` "multiple heads" in your directory | you created two revisions with the same parent; merge them with `alembic merge -m "merge" <a> <b>` inside your own branch label |
| A PR shows commits from main | you merged main into your branch — expected; the diff shows only your changes once main is up to date |
