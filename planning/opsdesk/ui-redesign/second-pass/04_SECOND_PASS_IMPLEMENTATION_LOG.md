# 04 Second-pass implementation log

What changed, phase by phase, against [00 Plan](00_PLAN.md). Every commit is on `feature/ops-platform` and carries `Workstream: M2-ops-platform`. Commits that touch M1's `features/assist/**` or M3's `features/travel/**` also carry `Approved: cross-ownership-approved`, which the user granted on 22 Dec ("Yes, edit them") for presentation-only changes.

Nothing here changes behaviour, routes, API contracts, permissions, data models, agent orchestration, or the consent and execution safeguards. Where a test asserted on old wording, the test was updated to the new wording. No assertion was removed.

## Phases 1–2: tokens, type and shared components (`c033ce6`)

- The root font size is back to 16 px. There is one type scale (12, 13, 14, 16, 20, 24, 32, 40, 56 px). `scripts/check-tokens.mjs` runs inside `npm run lint` and fails on raw colours and on off-scale arbitrary sizes.
- Semantic state tokens: `danger`, `warning`, `success`, `info` and `neutral`, each with text, soft background, line and solid. The old badge names `ok`, `warn` and `accent` are kept as aliases so nothing breaks. All uses in the app now use the new names.
- JetBrains Mono for references (`EntityRef`), with a copy button.
- New or reworked components in `web/src/design/`:
  - Badge, StatusBadge, PriorityBadge (P1 solid red), Button (`disabledReason` tooltip)
  - fields, EmptyState (compact and regular), Skeleton
  - `PageContainer` (full, wide 75 rem, narrow 47.5 rem; all left-aligned), `PageHeader` (back link, meta, actions)
  - Section, Panel, DescriptionList, FactStrip
  - Menu, Avatar, Stepper, Disclosure, FileDrop
  - Tabs with counts; Table with 48 px rows and a sticky header
  - Dialog and tooltip shadows.
- `@/design/labels` holds one label map for statuses, request types, SLA, operation, consent and booking states, assistant stages and policy keys. `labelFor` falls back to sentence case and warns in development. `humanizeText` translates known codes, policy keys and ISO dates inside machine-written sentences.

## Phase 4: operations screens (`bc9742f`)

- **Overview.** The situation sentence is the page description, with "Open triage" as the one primary action when tickets wait. Below it:
  - the **deadline board**: a proportional strip plus Past due, At risk, On time, Paused and In triage, coloured by state
  - "Needs attention now": the six most urgent tickets
  - "Waiting on a decision": escalation and approval counts, the latter from the existing approvals endpoint
  - a compact assistant panel.
- **Queues.**
  - Rows: time-left chip, the title as the row link, and "number · booking · agency" underneath.
  - Columns: priority badge, status badge, request type, free-cancellation date, "12 min ago" with the exact time on hover, and the assignee avatar.
  - Breached rows get a red left bar. A summary line sits above the table ("5 tickets · 2 past due · 3 at risk").
- **Ticket workspace.**
  - Header: reference, title, chips and one state-driven primary action (Assign to me, else Resolve).
  - Tabs: Conversation, Operations, Side conversations, History and Agent trace.
  - The details rail uses `DescriptionList`.

## Phase 5: sign in and homepage (`a3a5001`)

- **Sign in.**
  - "Try the demo" comes first: three role cards, the people in the chosen role, and a large "Enter demo as {name}" button.
  - `/login?role=agency|ops|supplier` preselects a role. It does not sign anyone in.
  - Email sign-in follows, unchanged.
- **Homepage.**
  - A split hero: about 25 words of description, two CTAs, and a browser-framed crop of the real ticket workspace that bleeds off the right edge.
  - Six headline capabilities instead of fifteen, plus an "Also in the demo" line.
- Page widths are consistent and left-aligned across assist, ops and travel.

## Phase 6: assistant, approvals, bookings and supplier (`abc737e`, `f678e8e`)

- **Assistant list.** "Conversation of 22 Dec", "Started 23:22 · 3 tickets raised", and the status in words. Session IDs are no longer used as titles.
- **Assistant conversation.**
  - The progress stepper uses plain steps ("Step 6 of 9 · Waiting for your decision").
  - "Sources checked" is a disclosure with no tool names.
  - Issue cards are numbered, with the request type and status as words. Findings sit in a disclosure, followed by "What you can do".
  - Handoffs say "A ticket was raised for TBO operations" and link to the ticket rather than printing its ID.
  - The conversation panel is sticky beside the board on wide screens.
- **Consent card.** "Approve this change: cancel booking" with a "Needs your approval" badge, raised above the other cards. The quote hash and item list are gone. Conditions read as words ("Waiver approved: Force-majeure waiver (airspace closure)"), and the valid-until time is local.
- **Approvals.**
  - The agency name replaces `agy_…`, via a shared `useAgencyName` hook in `web/src/api/names.ts` that reuses the operations agency cache.
  - "Open ticket" replaces the printed ticket ID.
  - Operation, consent and approval IDs are gone, and the history reads "sent to the supplier N times".
  - Every time is local and short (no "UTC" seconds).
- Every page heading shares one size and weight.
- The booking page has a real header.
- The supplier reply type is labelled ("What is your answer?").
- Evidence upload uses the drop zone instead of the browser's file input.

## Phase 7: the presentation crawl and what it found (`869e023` and the commit that adds this log)

`e2e/smoke/presentation.spec.ts` signs in as an operations lead, an agency user and a hotel. It visits every route (and the first ticket, booking, conversation and supplier thread) at 360, 390, 768, 1024, 1280, 1440 and 1920 px. It fails a screen that shows:

- an internal ID (`tkt_`, `ses_`, `opn_`, …), a bare ULID, an enum code (`snake_case`), a 13-digit timestamp or an ISO timestamp
- text whose computed size is off the type scale
- a page wider than the viewport
- an axe violation rated serious or critical (WCAG 2.1 A and AA).

That is 28 tests, about 40 s locally. Before trusting a clean run, the checks were made to fail on purpose: a planted paragraph with an ID, an enum, both timestamp kinds, an 18 px size, low contrast and an image without alt text. Every check reported it.

Problems the crawl found, now fixed:

| Found | Fix |
|---|---|
| `pending_supplier` in the assistant's option titles | Option titles go through `humanizeText`, like the explanations already did |
| `pending_supplier` in the description of a ticket the assistant raised | Descriptions written by the assistant or the system are translated. Descriptions a person typed are shown as typed |
| The conversation transcript scrolls on its own at ≥1024 px but could not be focused by keyboard (axe `scrollable-region-focusable`) | `tabIndex={0}` and a visible inset focus ring |
| A 31-character supplier reference (`CNX-` plus a ULID) pushed the conversation 34 px past a 360 px screen | The grid column can shrink, and references and bubbles wrap anywhere |
| A raw document ID under each uploaded file | Removed; the file name stays |
| `replaceAll('_', ' ')` in travel screens ("pending supplier", "awaiting consent") | `labelFor`, which gives "Waiting on supplier", "Waiting for consent" and so on |

Found by looking at the after screenshots:

- The tab strip scrolls sideways, which clipped the keyboard focus ring to a single bar. The ring is now inset.
- The Raised row read "Portal 21 Dec, 17:16". It now reads "21 Dec, 17:16 via Portal".

Test and CI fixes along the way:

- **Demo sign-in in e2e.** It now clicks the visible role and person cards. The previous helper called `.check()` on radios that are visually hidden, which hung until the 25-minute CI limit (run 51119285529 was cancelled that way).
- **Run labels.** Test records now get a short run label (`run mxyzkoa1`) instead of `Date.now()`. A 13-digit number in a ticket title is exactly what the crawl rejects, and it was the source of the junk titles on staging.
- **Journeys.** The side-conversation journey reopens the Side conversations tab after a reload. The escalation journey picks Escalations from the navigation, because the overview now links there too.

## Phase 8: record

- After screenshots: [`screenshots/after/`](screenshots/after/), the same routes and sizes as `before/`. The ticket workspace now has five tabs (`ops-ticket-tab1..5`).
- The homepage product images in `web/public/home/` were re-captured from the new UI: ticket workspace, at-risk queue, assistant investigation, consent card and supplier thread.
- [05 Visual QA](05_SECOND_PASS_VISUAL_QA.md) has the scores and what still looks wrong.

## Checks at the end

- `npx tsc -b`: clean. `npx vitest run`: 29 files, 161 tests passed. `npm run lint` (ESLint plus the token check): clean.
- Playwright, all 49 tests, locally against a freshly seeded API: passed, except `f1_thin` in one run. That run used a database where an earlier manual run had already cancelled TBOH-418230; it passed again on a fresh seed.
- CI on `869e023`: every job green, including e2e with the new crawl.

## Backend and seed changes recommended, not made

| Change | Why | Owner |
|---|---|---|
| Reset the staging database to the clean seed, and stop running write-making e2e journeys against staging | Clears the test tickets created before the run-label change. **Waiting for the user's yes.** | M2, with approval |
| A `make reset-demo` target | Puts the public demo back into a curated state before judging | M2 |
| The simulated supplier should issue short references (`CNX-48213`) instead of embedding a ULID | A 31-character reference is hard to read aloud or quote to a hotel. The crawl allows it only because it is the supplier's own reference | M3 |
| The approvals reason "Charge or refund meets the approval threshold." should name the amount and the limit | A manager has to work out why this one needed them | M3 |
| Fix: a consent approved by button shows as pending again after a reload | `features/assist/board.ts` applies the replayed `consent.requested` event over the session view, so the card shows Approve and Decline for a change that already went through. The API returns `approved`. This is logic, not presentation, so it was left for M1 or for the user's go-ahead | M1 |
