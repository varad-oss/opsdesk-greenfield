# Ticket operations and manager review

Machine 3 · M3-11 (#38) and M3-14 (#53)

## Compatibility

The existing transaction endpoints for execute, requote and withdraw accept an optional `expected_hash` query parameter. The staff panel sends the displayed quote's `quote_hash`. The ledger compares it with the active quote under the operation lock. A mismatch returns `consent_mismatch` without changing the operation. Clients omitting the parameter keep the previous behavior. No new route, event, state or migration is required.

Consent already includes the quote hash. Manager decisions refer to an approval request tied to one quote. Verification checks the provider receipt for a confirmed operation.

## Staff walkthrough

1. Open a ticket with a confirmed hotel booking. Select **New operation**, then preview a cancellation or a supported next-day stay. For a waiver, copy the approved waiver ID from the staff conversation. The supplier reference appears separately.
2. Check the server quote, including fees, refunds, any supplier conditions and expiry. Open it for consent. Record the agency decision only after receiving it for these terms. A decline withdraws the operation.
3. When review is required, an independent escalation manager or operations lead opens **Approvals**. Check the ticket, history and quote. Approve or reject with a decision note. Approval leaves submission to staff.
4. Return to the ticket and confirm **Submit to supplier**. Wait for confirmation, then verify the receipt. A temporary pre-submission failure can reuse the same execution key. Refreshing a quote invalidates prior consent and approval. A failure after submission needs reconciliation.

## Coverage

The transaction API test exercises a ₹60,000 charge, authorization, stale requests and duplicate execution. Browser component tests exercise a ₹60,000 refund, independent approval, decline, session changes, expired quotes, retry and verification. Journey C covers the supplier thread across a ticket reassignment.

OpenAI Codex assisted with implementation and tests.
