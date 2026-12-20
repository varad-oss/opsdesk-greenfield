# Flagship demo

Run the seed from `backend` against a migrated demo database with the owner connection configured. Use the archive option once for a large export rehearsal.

```sh
uv run python -m opsdesk.seed --scenario flagship --archive-rows 60000
```

For later refreshes omit the volume argument, use `make demo-reset` at the project root, or call `POST /api/v1/demo/reset` as an admin with the following body.

```json
{"scenario":"flagship"}
```

The reset summary counts four agencies, 14 users, five bookings and 129 live-table tickets. Archive rows are separate. Each owner writes its own schema. The Cases hook bulk-inserts synthetic closed records with PostgreSQL `INSERT … SELECT generate_series` and ignores existing IDs. Normal refreshes leave the archive alone. Repeating a volume request fills missing IDs. A smaller request preserves existing rows.

## Walkthrough

| Journey | Where to start | Expected result |
| --- | --- | --- |
| A | Priya asks about the refund for TBOH-415907 | The stay has cancellation OD-10941, refund follow-up OD-10988 and supplier refund RF-77120. |
| B | Layla raises a new ticket for TBOH-430115 about a guest arriving tonight in Dubai | The same-day booking is available for priority routing to Anita. Omar is offline. |
| C | Open OD-10996 as Anita | The transfer from Omar kept the Azure Creek and hotel contracting conversation. |
| D | Open the at-risk queue and Esha’s escalations | OD-11002, OD-11007 and OD-11011 start at risk. OD-10972 and OD-10979 await Esha. |
| E | Open Insights and Exports as Vikram | The four standard themes have activity in both weeks. A full export includes the archived records. |

The 120 resolved examples use OD-10300 through OD-10419. The two most recent seven-day periods contain 60 examples each. Their staff replies predate resolution. They leave active routing loads unchanged.

## Approval rehearsal

As Esha, open **Approvals** and inspect OD-10890. Wei’s synthetic message requests cancellation of TBOH-460000 only for a full INR 60,000 refund. The scenario uses the normal quote and consent checks, then stops at independent review. The example uses a separate future Singapore stay so the daily Dubai arrival can still be routed. A manager decision alone does not submit the cancellation.

The quote expires after 30 minutes. Refresh the demo for a new request. If the configured approval threshold is above INR 60,000, the example is skipped. Tests that call `load(scenario)` without an explicit reset do not initiate the approval workflow.

## Verification

```sh
uv run pytest -q -s tests/seed
```

The tests check all five journey starting points, verify the export in chunks, approve a synthetic request, time the admin refresh and confirm a fresh request replaces the old decision. The archive test uses a disposable test database. Travel commits before Cases performs its booking lookups. The approval rehearsal runs after the ticket is committed. If the load fails halfway, fix the cause and repeat the demo refresh.

OpenAI Codex assisted with implementation, documentation and tests.
