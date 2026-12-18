# 06 — Risk Assessment (regenerated)

Scale: likelihood and impact High / Medium / Low. Owner = who watches the trigger and acts.

| # | Risk | L | I | Trigger | Mitigation | Owner |
|---|---|---|---|---|---|---|
| R1 | Greenfield scope does not fit 8 days | H | H | I1 slips past D2 midday | de-scope ladder (`05` §6); P1/P2 overflow; fakes keep machines independent | IO |
| R2 | Claude Pro usage limits throttle progress | H | M | sessions end early on two consecutive days | 2–3 focused sessions/day; status files; targeted tests; humans do review and demo work off-limit | each operator |
| R3 | Three machines produce incompatible pieces | M | H | e2e fails at a boundary | contract-first, I0 stubs, generated snapshots, oasdiff, schemathesis, milestone e2e, revert-first | IO |
| R4 | Migration or schema conflicts | M | M | multiple heads / failing `alembic check` | schema per module; Alembic branch per owner; CI migration job | M2 |
| R5 | Bootstrap late or flawed (blocks everyone) | M | H | not green by D0 12:30 | precise checklist (prompt 03 §8.1); M1/M3 prepare designs and fixtures meanwhile; fix-forward on `main` | M2 |
| R6 | Private-repo branch protection unavailable (GitHub Free) | M | M | API returns upgrade-required | activate Pro via Student Developer Pack; else hook + deny rules + guard-main workflow | repo owner |
| R7 | Same GitHub account on all machines | M | M | team chooses Case B | required approvals 0 + recorded IO review; distinct `user.name`; recommend separate accounts for individual credit | IO |
| R8 | Live model slow, costly or erratic in the demo | M | H | F1 > 90 s or flaky in rehearsal | replay recordings first; scripted fallback; budgets; deterministic numbers; claim verifier | M1 |
| R9 | Agent takes a wrong or unsafe action | L | H | eval hard constraint > 0 | ledger checks in code; model cannot call transact tools; tests; approvals | M1, M3 |
| R10 | Cross-agency leak (MVP-7 failure on stage) | L | H | isolation test fails | RLS + scoped repositories + agent-as-user; isolation suites per module | all |
| R11 | Prompt injection via documents or supplier replies | M | M | red-team eval fails | spotlighting, allowlists, suspected-instruction flag, evals | M1, M3 |
| R12 | Accidental reuse of prototype/team code (rule breach) | L | H | clean-room check or review flags | contract §0, prompts, PR declaration, CI tripwire, do not clone old repos | all |
| R13 | Licence problem (GPL/AGPL dependency) | L | M | `licenses.sh` shows copyleft | single dependency owner; denylist PyMuPDF | M2 |
| R14 | Real personal data slips in | L | H | review finds real-looking data | `.example` domains, generated names, specimen documents; CLAUDE.md rule | all |
| R15 | Demo environment breaks before recording | M | H | staging error on D7 | `stable-*` tags, `demo-reset`, DB snapshot, local backup run, pre-recorded video | IO |
| R16 | Integration Owner overloaded | M | M | PRs wait > 1 window | M2 feature scope trimmed; P1 items movable; M1/M3 review IO's PRs | IO |
| R17 | A key person unavailable | L | H | — | status files + issues make any machine resumable by another person | all |
| R18 | Competitors show a stronger agent | M | M | finalist demos | lead with trust and completeness (consent, verification, isolation, evals) and TBO business numbers | all |
| R19 | Impact numbers challenged | M | M | judge questions assumptions | show assumptions, ranges and sources; separate vendor comparison | presenter |
| R20 | Deadline earlier than assumed | L | H | portal shows earlier time | confirm on D0; compress D6–D7 | IO |
| R21 | Contingency temptation: submit the old prototype | L | M | greenfield badly behind on D6 | team decision only; the old prototype remains untouched and runnable, but submitting it contradicts the clean-room decision — decide explicitly on D6, not by default | team |
