# 22 — Final Critical Review

**Date:** 15 Dec 2026. **Scope:** every document in `planning/opsdesk/` and `parallel-development/`, including the three prompts and the GitHub templates. **Rule followed:** weaknesses were fixed in the documents themselves; this report records what was found, what changed, and what remains.

## 1. Method

- Seven reviewer perspectives (§2), applied to the whole pack, then a second pass after the fixes.
- Mechanical checks actually run:
  - every file referenced across the pack exists (one missing reference found — this file — now written);
  - all 61 backlog items: every dependency ID exists and no item depends on a later milestone;
  - workflow, issue-form and ownership YAML parse; branch-protection and ruleset JSON parse; shell scripts pass `bash -n`;
  - `check_ownership.py`, `clean_room_check.sh` and the `pre-push` hook were exercised in a throwaway Git repository: own-path changes pass, another workstream's file fails, the IO label and `revert/*` branches are allowed, unknown branches fail, a denylisted term fails, pushes to `main` and to another workstream's branch are blocked, snapshot branches pass;
  - `create_issues.py` dry-run against the backlog with a stub `gh`: 61 issues produced.
- **Not run** (cannot be run before the repository exists): the GitHub Actions workflows themselves, `bootstrap_github.sh` against GitHub, `contract_diff.sh` (needs Docker and the oasdiff image), `check_alembic_heads.py` (needs the Alembic project). They are first exercised on D0; the bootstrap checklist makes CI green on `main` a done-criterion.

## 2. Findings by perspective and the revisions made

| # | Perspective | Finding | Severity | Revision (where) |
|---|---|---|---|---|
| 1 | Previous VoyageHack winner | The value must be visible in seconds; a long flagship can lose judges | Medium | **₹ at stake** banner on the Investigation board (prompt 02 §8.4); video front-loads the board (`07` §1) |
| 2 | Previous winner | Judges trust deployed, resettable demos | Medium | staging from `stable-*` tags, `demo-reset` < 20 s, replay recordings (`04`, `05`, prompt 04 §8.6) — already present, kept |
| 3 | TBO decision-maker | Supplier relationships could suffer from an agent that nags | Medium | policy `supplier.nudge.min_interval_hours` (24) enforced in `supply` (contract §16.4; prompt 04 §8.3) |
| 4 | TBO decision-maker | Must coordinate with existing automation, not duplicate it | High | explicit coordination table (`18` §4), adoption path (`03` §6), demo Q&A (`07` §6) |
| 5 | Travel ops specialist | Refunds in B2B go to agency wallets/credit lines/credit notes, not only the original method | Medium | `Refund.destination` added (contract §8.5; prompt 04 §8.1) |
| 6 | Travel ops specialist | Supplier waivers often come with conditions (e.g., rebook within 30 days) that change the deal | High | `Quote.conditions_text`, included in the quote hash and shown on the consent card; a conditional waiver therefore forces renewed consent (contract §8.6; prompts 02 §8.2, 04 §8.2) |
| 7 | Principal agentic AI engineer | Supplier answers can arrive before the run starts waiting; events could be missed | High | wait registry `agent.wait` with correlation keys; re-read the source on registration (contract §13, §8.11; prompt 02 §8.2) |
| 8 | Agentic engineer | Concurrent user messages during a run could fork the case file | Medium | one active run per session; queued messages (contract §13) |
| 9 | Agentic engineer | If the model can call execute or record consent, safety depends on prompts | High | `model_visible=False` for consent recording and all transact tools (contract §11.1) |
| 10 | Agentic engineer | Scripted-mode e2e needs fixtures before any real model work exists | Medium | M1 hand-authors fixtures for F1-thin (I1) and F1 (I2) (prompt 02 §14) |
| 11 | CTO | Framework lock-in to LangGraph | Low | orchestration wrapped behind `agent/runtime.py` (prompt 02 §8.2) |
| 12 | CTO | Database privileges for new schemas were unspecified; RLS could be bypassed by grants mistakes | Medium | contract §7 rule 8 (schema USAGE, default privileges, append-only revokes) |
| 13 | Skeptical judge | "Replay mode means the demo is canned" | Medium | live variation chosen by judges in the finale; eval panel shows live pass^3 (`07` §2) |
| 14 | Skeptical judge | Impact numbers look inflated | Medium | vendor comparison removed from savings; ranges and assumptions shown (`03` §5, `18` §2) |
| 15 | Machine operator | Bootstrap as one 2.5-hour block blocks M1/M3 | High | split into **B1** (backend, infra, CI, templates, ~11:00) and **B2** (frontend shell, ~12:00); M1/M3 start after B1 (prompt 03 §8.1, `00` §2, `05` §4) |
| 16 | Machine operator | One open PR per branch + continuous pushing would change PRs under review | High | PR **snapshot branches** `pr/<ws>/<slug>`; hook, ownership check and rulesets support them (`00` §3, `05` §6.4) |
| 17 | Machine operator | Several types used by endpoints and facades were never defined (`SlaPolicy`, `AuditEvent`, `Notification`, `BulkPlan`, `EvalSummary`, `ReconfirmResult`, `OperationSummary`, `EscalationSummary`, `ToolSchema`, `JobSpec`; on the second pass also `AgentStreamEvent`, `TenantContext`) | High | contract §8.11, §8.1 and §10.3 define all of them; a script now checks §9 and §12 for undefined type names |
| 18 | Machine operator | Import rules would have forbidden `main.py`, the contracts exporter and the tool registry from doing their jobs | Medium | explicit import exceptions (contract §1.2) |
| 19 | Machine operator | Missing env variables for the web API base URL and demo timings | Low | `VITE_API_BASE_URL`, `OPSDESK_SUPPLIER_AUTORESPONDER_DELAY_S`, `OPSDESK_BOOKING_CONFIRM_DELAY_S` (contract §2) |
| 20 | Machine operator | `make contracts` regenerates every module; committing others' files would trip ownership | Low | CLAUDE.md rule 4: commit only your modules' regenerated files |
| 21 | Machine operator | Ops console needs a per-run stream for the trace panel | Low | `/agent/runs/{run_id}/stream` (contract §9.3) |
| 22 | Machine operator | Agent stream types need a generator | Low | `json-schema-to-typescript` added to the stack (contract §6.4; prompt 03 §8.1) |

## 3. The brief's evaluation questions

| Question | Verdict | Evidence |
|---|---|---|
| Genuinely differentiated? | Yes | `18` §3 capability table; `19` §3.6 public field; trust features no public entry shows |
| Agent central and sophisticated? | Yes | `20` §2–§5; a full workstream (M1) |
| Completes real multi-step workflows? | Yes, by design; proven only when I2 passes | flagship stages 1–9 with ledger execution and verification |
| External research meaningful? | Yes | source authority ladder; flight status, advisories, supplier systems, KB; web is a disabled last resort |
| Document intelligence beyond extraction? | Yes | validation, corroboration, authenticity signals, injection flagging (`20` §4 stage 4; prompt 04 §8.5) |
| Respects all official requirements? | Yes | `02` intact matrix + mapping |
| Genuinely greenfield? | Yes | contract §0, prompts §5a, CI tripwire, PR declaration |
| No private team code reused or recommended? | Yes | all reuse recommendations withdrawn (`18` §2) |
| Past winners researched adequately? | Mostly | 2024 podium and winner's project found; 3.0 winner's project still unknown (`19` §7) |
| Competitive analysis deep enough? | Yes for a hackathon decision | workflows and implementation choices of Sierra, Decagon, Fin, Zendesk, travel majors |
| Three workstreams parallel in practice? | Yes, with discipline | contract-first stubs, fakes, scripted model, milestone e2e (`21` §7) |
| Missing shared contracts? | None found after revision | contract §8.11 added; second pass found no undefined type in §9 |
| Prompts complete and independently actionable? | Yes | each covers the 16 required items (sections 1–15 + clean room + limits) and its own backlog |
| GitHub workflow practical? | Yes | tested hook/ownership/clean-room scripts; protection JSON; commands for both account cases |
| One coherent repository? | Yes | single repo, ownership map, router/slot aggregation, Alembic branches |
| Integration realistic? | Yes, if milestones hold | merge windows, provider-first order, revert-first recovery, de-scope ladder |
| Flagship beats a conventional chatbot? | Yes | parallel investigation, document validation, conditional consent, supplier loop, verification, handoff |
| Defensible business and technical story? | Yes, with stated assumptions | `03` §5, `04` §6, `07` §6 |

## 4. Failure modes with three independent Claude instances

| Failure mode | How it would happen | Controls now in place |
|---|---|---|
| Incompatible APIs | M1 assumes a field M3 never returns | DTOs fixed in contract §8; stubs at I0 return contract shapes; snapshots + oasdiff + schemathesis; fakes maintained by providers |
| Schema disagreements | two machines model the same entity | one owner per entity and schema; no cross-schema FKs; business keys (`booking_ref`) across modules |
| Conflicting ownership | a session "helpfully" edits another module | ownership map, CODEOWNERS, ownership CI, pre-push hook, deny rules, CLAUDE.md rule 2 |
| Ambiguous requirements | each session interprets "routing" differently | contract sections with exact states, rules and examples; demo identifiers shared; IO decides within 1 h |
| Incomplete integration | features work on branches but not together | milestone e2e suites, required e2e from I1, merge windows twice daily, `stable-*` tags |
| Silent contract drift | a session renames a field to "fix" a test | breaking-diff CI gate + CCR flow; generated files per module |
| Lost context between sessions | usage limits end a session mid-task | status files, issues, ADRs, session protocol |

## 5. Second pass

After the revisions, a second review of the contract, prompts and coordination documents — including a script that lists every type name used in the contract's API and facade sections without a definition — found two more undefined types (fixed, row 17) and no new high-severity issues. Residual low-severity items are listed below as limitations rather than silently accepted.

## 6. Remaining limitations (honest)

1. **Schedule risk is real.** Eight days for a greenfield product of this scope is aggressive; success depends on the bootstrap landing on D0 and I1 holding on D1. The de-scope ladder (`05` §6) protects the demo, not the full scope.
2. **Claude Pro usage limits** are not precisely known for this workload; the plan assumes two to three productive sessions per machine per day.
3. **Model quality, latency and cost are estimates** until the D6 live eval run; the ₹5–12 per case target may move.
4. **The 3.0 winner's project is unknown**; our winner analysis relies on 2024, 2.0 and the 3.0 first runner-up.
5. **TBO's internal processes and API behaviours are inferred** from public sources; mocks are plausible, not authoritative.
6. **CI and GitHub automation are untested on GitHub** until D0; the scripts were tested locally where possible.
7. **Branch protection depends on GitHub Pro** for a private repository; the fallback is deterrence, not enforcement.
8. **Shared-account setups weaken review and attribution**; separate accounts are strongly recommended.
9. **The prototype-round deadline** is taken from the competition listing (24 Dec); confirm the exact time on the portal.
