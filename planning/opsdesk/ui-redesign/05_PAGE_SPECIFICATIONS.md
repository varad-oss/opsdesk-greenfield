# 05 — Page specifications

Layout and component rules for the major pages, as built. "Owner" is the machine whose folder holds the page (M1 `features/assist`, M2 everything else under `web/src`, M3 `features/travel`). M2 changed only M2 pages. Other owners' pages inherit the new shell and tokens without code changes.

## Shared page anatomy (all app pages)

```
┌ sidebar (navy) ┬ top bar: breadcrumb ··········· presence · bell · user · Sign out ┐
│ brand          ├────────────────────────────────────────────────────────────────────┤
│ Queues         │ PageHeader: h1 + one-line description            [actions]         │
│  Triage ▌      │ section h2 ─────────────────────────────────────────────────────── │
│  …             │ content (cards, tables)                                            │
│ Reporting      │                                                                    │
│ [Collapse]     │                                                                    │
└────────────────┴────────────────────────────────────────────────────────────────────┘
```

Below 1024 px the sidebar is replaced by "Open menu" in the top bar. Below 768 px, tables in stack mode become cards.

## Public homepage `/` (M2, `app/home/`)

- **Hero (navy):** h1 "Travel operations, resolved — not just ticketed.", one paragraph on who does what, **Explore the demo** (primary, to `/login`) and **See how it works** (to `#how-it-works`), the demo-user count ("No account needed"), then a real ticket-workspace screenshot that overlaps into the next section. Caption: "Synthetic demo data".
- **Product:** "Three portals around one ticket". Three portal descriptions, then four alternating text and screenshot rows (assistant investigation, consent card, At risk queue, supplier thread).
- **Capabilities:** three groups of five, each item an icon, a title and one sentence.
- **How it works:** seven numbered steps (it is a real sequence).
- **Security (navy):** seven safeguards, each a title plus the mechanism.
- **Try it:** closing call to action, then a footer.
- **Phone:** the header collapses to brand, Menu and Sign in. The menu closes after a choice. No sideways scroll at 360 px (checked by `e2e/smoke/home.spec.ts`).

## Sign-in `/login` (M2, `app/LoginPage.tsx`)

- **Grid:** `lg:grid-cols-[20rem_1fr] xl:grid-cols-[28rem_1fr]`. On phones the navy panel becomes a header band (statement and disclaimer only).
- **Form:** `max-w-sm`, `noValidate`. Empty fields show inline errors with `aria-invalid`. The password toggle is labelled Show/Hide with `aria-pressed`. While signing in, the submit button shows a spinner and every button is disabled. The server's error appears in a `role="alert"` box.
- **Demo users:** three columns from 768 px (one column on phones). Each person is a compact button: initial, name, one-line note (truncated). The button being used shows a spinner in place of the initial.

## Operations Overview `/ops/overview` (M2)

1. PageHeader "Overview".
2. **Deadlines:** "N unfinished tickets", the one-line situation sentence, then five tiles (Past due, At risk, On time, Paused, In triage). Past due and At risk link to the At risk queue, and In triage links to Triage. Tiles are `grid-cols-2 lg:grid-cols-5`.
3. **Needs attention now:** the first five tickets of the `at_risk` view, each showing the SLA chip, title (link), ticket number, booking reference, agency and assignee. "See all at-risk tickets" sits top right. Has empty, loading and error states.
4. **Assistant:** evaluation tiles with how they were produced ("From N test scenarios with scripted answers, not live tickets") and a link to the evaluation. With no run yet, an empty state says when results appear.

## Queues: Triage, My queue, At risk (M2, `QueuePage.tsx`)

- **Columns:** Time left · Ticket (title, number, booking) · Priority · Status · Request · Agency · Free cancellation · Raised (+ Assigned to on At risk).
- Time left comes first because it decides the order of work.
- **Stack mode below 768 px:** the title spans the card, then labelled values wrap in rows.
- "Show more" loads the next page. There is no infinite scroll. Live updates refresh the list.

## Ticket workspace `/ops/tickets/:id` (M2, with M1 and M3 slots)

- **Header:** title, ticket number, status, priority, SLA chip. Actions on the right: Assign to me (primary), Assign, Escalate, Mark as pending, Resolve.
- **Main column:** tabs Conversation / History / Agent trace. Then the reply box with Reply / Internal note tabs, saved replies, and "The agency sees this." Then Operations (M3 slot) and Side conversations.
- **Side panel:** Details (assignee, agency, requester, request type, region, booking, free cancellation, first-reply and resolution due) and Booking (M3 slot: hotel, stay, guests, amount, cancellation policy).
- **Phone:** one column, with actions wrapping under the title. Checked with no sideways scroll at 360 and 390 px.

## Agency portal (M1 assistant, M2 tickets, M3 bookings)

- **Assistant `/agency/assist`** (M1): conversation on the left, the investigation board on the right (stages, checks, findings with source chips), and consent cards inline. M2 did not change it. It inherits the shell.
- **Tickets `/agency/tickets`** (M2): PageHeader with **New ticket**. The table is stack-enabled (Ticket · Status · Type of request · Booking · Last update).
- **Booking `/agency/bookings/:ref`** (M3): unchanged, inherits the shell.

## Supplier portal `/supplier/inbox` (M3)

Unchanged by M2. It inherits the navy shell with a single "Inbox" link. Its own header (icon, title, subtitle) and centred column predate `PageHeader`. Aligning it is left to M3 (see `07_FRONTEND_QA_REPORT.md`).

## Approvals, disruptions (M3), insights, exports (M2)

- **Insights, Exports (M2):** PageHeader, sections with h2, and the theme ticket table in stack mode.
- **Approvals, Disruptions (M3):** unchanged, inherit the shell, and fit at 360 px.
