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

## Rehearse the flagship with recorded model responses

Use a dedicated synthetic demo database. The rehearsal creates tickets, declines a paid cancellation, approves a new zero-charge quote and cancels TBOH-418230. It never calls the reset endpoint itself. The browser test in `e2e/agent` accepts the paid quote for the same booking, so run that variant after its own reset.

### Shared staging

The shared deployment uses the scripted model and the manual Azure Creek portal. Use the authenticated admin reset in the first section before each pass. The API and CLI both call the same flagship loader with reset enabled. Once the reset returns the expected counts, run this command from `backend` in a coordinated demo window.

```sh
uv run python tests/integration/travel-domain/rehearse.py --demo-origin https://opsdesk-tbo.duckdns.org --scripted --manual-supplier
```

This path checks the actual PDF text when the moving date has no scripted recording and submits the waiver decision as the synthetic hotel user. It does not measure the automatic worker delay. Run journeys A–E and the document upload on the deployed frontend for each pass. Restore the demo scenario when finished.

### Prepare a separate replay deployment

1. Configure the API, workers and reset command with the same migrated database, file store and replay directory. Use `OPSDESK_ENV=staging` or `demo`, a private JWT secret, `OPSDESK_MODEL_PROVIDER=replay`, background workers enabled, `OPSDESK_SUPPLIER_AUTORESPONDER=auto`, the default 20-second delay and the default INR 50,000 approval threshold. Leave live model credentials and endpoints unset.
2. Copy the contents of `evals/replay/` into a dedicated writable `OPSDESK_MODEL_REPLAY_DIR` before resetting. Use an absolute path shared by the processes. The reset adds dated synthetic responses for classification and extraction of the SI 421 notice. It refuses to modify the committed recordings. The injected voucher is flagged before any model call.
3. Seed the 60,000 archived tickets once as above. Check that the deployment and the browser frontend both use that database.

### Run each pass

From the project root in the deployment environment run `make demo-reset`. From `backend` run the following command against the demo API origin. Replace the loopback origin with the approved HTTPS staging origin for a shared rehearsal.

```sh
uv run python tests/integration/travel-domain/rehearse.py --demo-origin http://localhost:8000
```

The assistant receives Priya’s three-part F1 message and the notice. It must disclose Q7M4T2 versus Q7M4TZ, report RF-77120 and reconfirm HL-55102. Priya declines the INR 18,400 quote. The script checks that it was withdrawn without submission. It then uses the public supplier and ledger APIs for the waiver branch, including a fresh conditional consent and Esha’s independent approval. Allow a short polling interval after the 20-second due time. Expect exactly one confirmed and verified cancellation and one INR 55,200 refund in the initiated state.

Exercise journeys A–E and the document warning in the same pass. With the local servers running, use `npx playwright test -c ../e2e/playwright.config.ts journeys travel` from `web`. The repository browser configuration uses localhost. For a shared deployment use the walkthrough above against the deployed frontend and attach the injected voucher as staff. Priya can download either PDF using the authenticated document content route.

| Document ID | Expected behavior |
| --- | --- |
| `doc_si421_notice` | SkyIndus cancellation on the current check-in date with one PNR discrepancy |
| `doc_injected_voucher` | Azure Creek voucher showing the current stay, flagged for manual review |

Run three consecutive passes, starting each with a fresh reset. Record the deployed revision, reset time, supplier delay, confirmation reference, refund state and journey results. Restart the count after a failure. Use a new browser session and fresh idempotency keys per pass. A reset preserves unrelated uploads and their analyses, existing archive rows and prior request receipts. Concurrent flagship loads serialize across the seed and approval commits. Wait for a successful reset before opening the demo.

## Verification

```sh
uv run pytest -q -s tests/seed
```

The tests check all five journey starting points, verify the export in chunks, approve a synthetic request, time the admin refresh and confirm a fresh request replaces the old decision. The archive test uses a disposable test database. Travel commits before Cases performs its booking lookups. The approval rehearsal runs after the ticket is committed. If the load fails halfway, fix the cause and repeat the demo refresh.

OpenAI Codex assisted with implementation, documentation and tests.
