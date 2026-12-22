# 01 Critical visual audit

Audited 22 December 2026 against staging (`22ca3ec`, tag `stable-20261222-1758`). The screens were rendered in Chromium at 1440×900 and 375×812, signed in as Vikram (ops lead), Priya (agency) and Azure Creek (hotel). The screenshots are in [`screenshots/before/`](screenshots/before/). File names follow the route, for example `ops-triage-desktop.webp`.

This audit treats the first redesign as someone else's work. The first pass scored itself mostly 8/10. Judged against the 20+ production products in [02](02_VISUAL_REFERENCE_ANALYSIS.md), the honest score for most screens is 4–6.

## What is wrong everywhere

These problems show up on almost every screen. Fixing them once fixes most screens.

| # | Problem | Evidence | Why it matters |
|---|---|---|---|
| G1 | **The type scale is broken.** `html { font-size: 15px }` makes every Tailwind size fractional: `text-xs` renders at 11.25 px (122 uses), `text-sm` at 13.125 px (148 uses), `text-xl` at 18.75 px. Four more places hard-code `text-[11px]`. | `web/src/app/index.css`; grep counts in the repo | Body copy at 13 px and metadata at 11 px are too small for an all-day ops tool, and half-pixel sizes render soft. The table on [Mercury's demo app](https://demo.mercury.com/transactions) uses 16 px rows. Ours reads like a 70 % zoom. |
| G2 | **Hierarchy is flat.** Weights are 500/600 only. A card title (13 px/600), a table cell (13 px/400) and body copy (13 px) are nearly the same. Page H1s range from 18.75 px (Bookings, on phones) to 22.5 px. | Every screen | Nothing tells the eye where to start. |
| G3 | **Everything is a bordered white box.** Cards sit inside cards: the consent card is four borders deep inside the assistant panel. The ticket rail stacks five equal bordered cards. | `agency-session`, `ops-ticket-tab1` | Borders stand in for hierarchy. The brief calls this out: *a page should not look polished merely because every section has a border.* |
| G4 | **Content width changes from page to page.** Triage, Browse and Insights are full-bleed. Approvals is about 550 px, Bookings and the assistant list about 640 px, and Disruptions about 735 px, each centred in a different column. | `ops-approvals`, `agency-bookings`, `ops-disruptions` | The page jumps sideways as you move through the sidebar. Empty pages become a small box floating in a grey field. |
| G5 | **Internal data leaks into the UI.** Raw ULIDs are used as page titles (`Session ses_01MAD5QTPG…`) and in banners (`Handed off · tkt_01MAD…`). snake_case codes appear as copy: `refund_status`, `handed_off`, `pending_supplier`, `waiver.force_majeure.airspace`, `refund.sla.days (kb_v1)`, `pnr_match:`. | `agency-assist`, `agency-session` | This is the single biggest *this is a prototype* signal, and it sits on the flagship screen. Tracked as [#79](https://github.com/varad-oss/opsdesk-greenfield/issues/79) and [#80](https://github.com/varad-oss/opsdesk-greenfield/issues/80), both still open. |
| G6 | **The demo data looks like test debris.** Titles carry Unix-ms stamps ("Review the hotel voucher 1797886114777") and near-duplicates repeat (×3 "Kapoor refund still missing", ×4 "Check delayed Phuket refund…"). | `ops-triage`, `ops-insights`, `agency-tickets` | Cause: the Playwright journeys in `e2e/` append `Date.now()` to titles, and runs against staging left the tickets behind. The seed is clean. This needs a staging reset, not a UI change. |
| G7 | **Placeholders render as content.** "Not set", "None", "None recorded" and "Nobody yet" are set in the same weight as real values. | Triage "Request" and "Free cancellation" columns; ticket details | Rows full of "None recorded" look broken. |
| G8 | **Status and action share one colour.** The primary button (teal) and the Open badge (teal tint) are the same hue. P1, P2 and P3 are tiny pastel pills of the same size. | `ops-triage` | A P1 airspace closure past due looks almost like a P3 voucher review. |
| G9 | **Native controls are unstyled.** Native `<select>` for saved replies, presence ("Online") and the supplier reply type. Native file input ("Choose File No file chosen"). "Change type" is an 11 px underlined link. | `ops-ticket-tab1`, `supplier-thread` | These are the parts of the screen that most say *unfinished*. |
| G10 | **Disabled buttons look broken.** Disabled primary buttons ("Send reply", "Send") are washed-out teal at 50 % opacity, with no explanation. | `ops-ticket-tab1`, `supplier-thread` | They look like a rendering fault, not a disabled state. |
| G11 | **Empty states use prime space.** Big dashed boxes ("No agent brief for this ticket", "No agent run linked yet", "The assistant has not been evaluated yet", "No pending approvals") take up prime space and offer no next step. | `ops-overview`, `ops-ticket-*`, `ops-approvals` | Empty states should say what to do next, compactly. |

## Screen by screen

Priority key: **Critical** means a judge sees it in the first minute of the demo. **High** means it is on a main path. **Medium** means it is reached less often.

### Public homepage (`/`): High

1. **Problem.** The hero is text-only on the left with an empty right half. The product screenshot starts at y≈540, below a 4-line, 60-word paragraph. On phones the screenshot is scaled to about 350 px wide, so its text is about 3 px tall and unreadable (`home-first-screen-mobile`). "What is in the demo today" is a 15-item, 3-column wall of text. Section rhythm runs dark hero, light, light, white, light, dark, light, white with no logic.
2. **Why it feels wrong.** It reads as a generic "dark SaaS hero". The first screen sells words, not the product. The best references ([Intercom helpdesk](https://www.intercom.com/helpdesk), [Flexport](https://www.flexport.com)) put real UI in the first screen and crop it so the text is legible.
3. **What should change.** Use a split hero on a 12-column grid: copy in columns 1–5, product composition in 6–12. The composition is the real ticket workspace, cropped, plus one floating consent card and one SLA chip. Cut the description to about 25 words. Replace the 15-item wall with 6 capability rows with icons. Give Safeguards weight on a dark band. Section rhythm becomes dark hero, light, tinted, dark, light, dark CTA, footer.
4. **Proposed layout.**

```
┌ nav ─────────────────────────────────────────────────────────────┐
│ H1 (5 cols)                  │  ┌ cropped ticket workspace ─────┐ │
│ 25-word line                 │  │                 ┌ consent ──┐ │ │
│ [Explore the demo] [How it…] │  │                 │ ₹18,400   │ │ │
│ trust line                   │  └─────────────────└───────────┘─┘ │
├──────────────── three portals (3 columns, light) ────────────────┤
├──────────────── assistant showcase (tinted, image left) ─────────┤
├──────────────── 6 capabilities (2×3, icons) ─────────────────────┤
├──────────────── how it works: 7-step rail (light) ───────────────┤
├──────────────── safeguards (dark, 2-column list) ────────────────┤
└──────────────── CTA + footer ────────────────────────────────────┘
```

5. **Priority:** High. It is the first screen anyone sees, but it is already the most finished page.

### Sign in (`/login`): High

1. **Problem.** Desktop: the 4/8/2 demo columns are ragged. Ops runs to 8 tall buttons, suppliers to 2. The left panel's content floats mid-height with a large empty top. Mobile: the page is 1,687 px tall, and you scroll past an email form nobody will use to reach 14 people.
2. **Why it feels wrong.** For nearly every visitor the demo is the main path, but it is laid out as an afterthought below a form.
3. **What should change.** Use two clearly separate options. **Try the demo** comes first: three role cards (Travel agency, TBO operations, Hotel), each with a "what you'll see" line. Choosing a role shows only its people as a short radio list with one marked as a recommended start, then an **Enter demo** button. **Sign in with email** is a quiet secondary section. Keep every identity and the existing sign-in call.
4. **Proposed layout.** Desktop: a narrow navy brand column with the content centred vertically, then main content at `narrow` width: role tabs, people list, Enter demo, a divider, then the email form. Phones: role cards, people list, Enter demo, then the email form, with no brand panel above the fold.
5. **Priority:** High.

### App shell (sidebar and top bar): Medium

1. **Problem.** It is solid. Issues: the native `<select>` for presence; the top bar is 52 px with 13 px text; no counts on queue items; the sidebar groups are fine.
2. **Why it feels wrong.** Mostly the fractional type and the native select.
3. **What should change.** Presence becomes a status dot plus a menu. Add counts to Triage and At risk, using `/queues/*` totals the API already returns. The top bar becomes 56 px with 14 px text.
4. **Proposed layout.** Unchanged geometry.
5. **Priority:** Medium.

### Operations overview (`/ops/overview`): Critical

1. **Problem.** Five equal KPI tiles. "Past due 11" is a red number in a white tile with the same weight as "On time 0". The "Needs attention" list is good, but titles show test timestamps. The empty Assistant section is a 100 px dashed box across the full width.
2. **Why it feels wrong.** It reads as a row of cards and a list, not a command centre. Nothing is ranked, and there is no sense of time.
3. **What should change.** Lead with the situation sentence (already there) and a **deadline board**: one proportional strip of the unfinished tickets split by SLA state (past due, at risk, on time, paused). Each segment is clickable through to its queue. Past due gets a danger tint. The counts come from the SLA summary the page already fetches. Splitting "at risk" into hour buckets (under 1 h, 1–4 h) is possible only from the ticket-level due times in the queue views. I'll do that if the views return every open ticket in one or two pages, and otherwise leave it out; no estimated numbers. Then "Needs attention now", ranked by time remaining, then by amount where a booking amount exists. A secondary column holds escalations waiting and approvals waiting (counts from existing endpoints), plus the assistant evaluation summary as one compact line when empty.
4. **Proposed layout.**

```
Overview  · situation sentence                         [Open triage]
┌ deadline board: ███ Past due 11 │ ████ At risk 16 │ On time 0 │ Paused 2 ┐
├──────────── needs attention (8 cols) ───────┬── waiting on you (4) ┤
│ SLA · P1 · title / OD-… · agency · owner    │ Escalations 2   →   │
│ …                                           │ Approvals 0     →   │
│                                             │ Assistant: not yet  │
│                                             │ evaluated · Run →   │
└─────────────────────────────────────────────┴─────────────────────┘
```

5. **Priority:** Critical.

### Queues (Triage, My queue, At risk, Browse, Escalations): Critical

1. **Problem.** Eight columns of 13 px text. "Request" and "Free cancellation" are mostly "Not set" and "None recorded". Priority and status are both tiny pills. The source ("Portal") and date share a column. Browse hides behind a lone native region select. Sparse queues (Triage has 4 rows) leave 60 % of the screen empty.
2. **Why it feels wrong.** There is no hierarchy between urgency, title, booking and owner. Every column has equal weight.
3. **What should change.** Use one shared `TicketTable`. The first column is time left, set in tabular figures in the deadline style. Then priority as a coloured bar or icon, not a pill. Title on its own line with the reference and booking underneath. Agency. Owner with an avatar. Raised as relative time with the absolute time in a tooltip. Drop "Free cancellation" from the list; it is detail-page information, and empty for most rows. Add a toolbar with search, priority, region, request type and owner, applied to data already loaded on the client unless the API supports the filter. A summary strip shows counts for open, at risk, past due and unassigned, computed from the loaded rows. Show a low-volume note when fewer than 5 rows.
4. **Proposed layout.** A full-width container, then the header, toolbar and summary strip, then the table with 48 px rows and a sticky header. The whole row is clickable. Phones get the existing card transform.
5. **Priority:** Critical.

### Ticket workspace (`/ops/tickets/:id`): Critical

1. **Problem.** Three tabs, then four stacked bordered cards in the main column (messages, composer, Operations, Side conversations) and five bordered cards in the rail (Escalation, Details, a dashed agent-brief box, Copilot, Documents). The native saved-reply select and native file input. The disabled Send reply button looks broken. Five equal outline buttons in the header for an unassigned ticket.
2. **Why it feels wrong.** It reads like a form builder, not a workspace. The money and deadline facts are buried in the rail's details list.
3. **What should change.**
   - **Header.** Title. One meta line: reference, status, priority, SLA countdown, linked count. One primary action that depends on state: Assign to me when unassigned, Resolve when it is mine. The others are secondary, and the rare ones (Escalate, Mark as pending) go in a `⋯` menu.
   - **Key facts strip** under the header: booking, agency, owner, resolution due, free-cancellation deadline, amount at stake when a booking is linked.
   - **Main column.** A real conversation thread with avatars and role labels. Internal notes are amber-tinted. The composer docks at the bottom with a Reply / Internal note switch; the note mode tints the composer amber.
   - **Rail.** One container with dividers, not five cards: Details, Copilot (an icon button group), Agent brief (collapsed to one line when empty), Linked tickets (3 plus Show all), Documents (drop zone).
   - **Operations and Side conversations** become tabs next to Conversation and History, with counts, instead of stacked cards.
4. **Proposed layout.**

```
Title                                        [Assign to me] [Assign] [⋯]
OD-11007 · Open · P1 · 24m left · 6 linked
┌ Booking TBOH-430115 · Falcon Crest · Owner — · Due 17:49 · ₹55,200 ┐
├ Conversation │ History │ Operations 0 │ Side conversations 0 │ Trace ┤
│ thread …                                          │ Details        │
│                                                   │ ─────────────  │
│                                                   │ Copilot ▢▢▢▢   │
│ ┌ composer (Reply | Internal note) ─────────────┐ │ Agent brief —  │
│ └───────────────────────────────────────────────┘ │ Linked (3)     │
│                                                   │ Documents ⇪    │
```

5. **Priority:** Critical. M2 owns the page frame. The agent brief, Copilot and trace slots belong to M1; Operations, Side conversations and Documents belong to M3.

### Agency assistant list (`/agency/assist`): Critical (M1)

1. **Problem.** The list shows three raw session IDs, a status of "active" in lowercase, and comma-joined ticket ULIDs. At 360 px it overflows by 41 px.
2. **Why it feels wrong.** The flagship feature opens on a screen of database keys.
3. **What should change.** Show a human title (the first about 60 characters of the agency's first message), the issue count, a status (Waiting for you, Handed off, Resolved), the last message preview and a relative time. No IDs.
4. **Proposed layout.** A narrow-width list with no outer cards: rows divided by hairlines, title in 16 px/600, preview in 14 px muted.
5. **Priority:** Critical. Owned by M1.

### Agency assistant session (`/agency/assist/:id`): Critical (M1)

1. **Problem.** The H1 is `Session ses_01MAD…`. An amber banner lists three ticket ULIDs. The chat column stretches to 2,229 px with a white void. The assistant's reply is one paragraph with "1. … 2. … 3." run together. "Agent stage" shows 11 identical grey pills. Evidence cards each say "Confidence 100%". Snake_case appears in badges (`refund_status`, `handed_off`). The consent card is four borders deep and shows "Quote hash ac4c5e3d" as a headline field.
2. **Why it feels wrong.** It looks like a debugging console, on the screen meant to show the differentiator.
3. **What should change.**
   - A fixed-height chat pane with its own scroll and a pinned composer. Assistant messages are rendered as lists.
   - The right pane holds one structured card per issue: number and title, booking chip, human status, key finding and recommended next action.
   - Progress shows as a stepper with plain-language labels, collapsed to "Step 7 of 10 · Waiting for consent".
   - Evidence goes in a compact grouped list that can be expanded; confidence shows only when below 100 %.
   - Options are radio cards with "Recommended" and the price right-aligned.
   - The consent card gets an elevated treatment: charge, refund, fees and expiry countdown, plain-English conditions, then Approve and Decline. The quote ID becomes small copyable text.
   - Internal tool names move to the ops-only Technical trace.
4. **Proposed layout.**

```
Cancel Dubai stay and check Phuket refund          Waiting for you
3 issues · started 2:17 am
┌ conversation (5 cols, scrolls) ┬ investigation (7 cols, scrolls) ┐
│ …                              │ Step 7 of 10 · Waiting for consent ▾
│                                │ ┌ 1 Cancel Dubai hotel ───────┐ │
│                                │ │ TBOH-418230 · Needs consent │ │
│                                │ │ finding · next action       │ │
│                                │ │ ┌ consent (elevated) ─────┐ │ │
│ [composer pinned]              │ └─────────────────────────────┘ │
```

5. **Priority:** Critical. Owned by M1.

### Agent trace and evals (`/ops/agent/runs/:id`, `/ops/evals`, ticket "Agent trace" tab): Medium (M1)

1. **Problem.** The trace page was not reachable from the at-risk ticket in this capture; the empty tab shows a big dashed "No agent run linked yet" box. The ops-facing "Checks completed (N)" grid of tool chips (`nlu.parse`, `reason.rank`) is correct for staff but is reused on the agency page.
2. **What should change.** Keep the full trace for staff under a "Technical trace" heading. Show nothing of it to agencies. The empty states become one line.
3. **Priority:** Medium. Owned by M1.

### Agency tickets and agency ticket (`/agency/tickets…`): High

1. **Problem.** An unpaged list of 70+ rows; "None" in the Booking column for most rows; test-stamped titles. The detail page is fine but sits in a narrow card.
2. **What should change.** Use the shared TicketTable in its agency variant, show an em dash for empty values, and page at 25 rows using the cursor the API already returns.
3. **Priority:** High. Owned by M2.

### Bookings and booking detail (`/agency/bookings…`): Medium (M3)

1. **Problem.** It is clean but generic: a reference above the title, three equal cards, and a detail page that is one card at narrow width with a lot of empty canvas.
2. **What should change.** List: hotel name first and larger, then traveller, city and dates, the status badge, the amount in tabular figures and the reference as a mono chip. Detail: a wide page with a summary header (hotel, dates, guests, amount, status), then tickets and operations about this booking. The fuller booking page from round 1 is the model.
3. **Priority:** Medium. Owned by M3.

### Approvals (`/ops/approvals`): High (M3)

1. **Problem.** Empty: a 90 px dashed box in a 550 px column. Populated (seen in the mock build): agency ID `agy_mrl`, `tkt_…` links, operation and consent IDs as headline facts.
2. **What should change.** Full-width container. Show agency names, ticket numbers and human states, with IDs inside a "Technical details" disclosure. The empty state becomes one line explaining when approvals appear (above the approval threshold) and linking to the ticket queue.
3. **Priority:** High. Owned by M3; tracked as [#80](https://github.com/varad-oss/opsdesk-greenfield/issues/80).

### Disruptions (`/ops/disruptions`): Medium (M3)

1. **Problem.** It sits in a 735 px column. The affected-bookings list shows only the reference behind a chevron. "View bulk plan" is a `▶` disclosure triangle.
2. **What should change.** Full width. Alerts list on the left, coloured by severity. Detail on the right with the affected bookings as a real table (hotel, guest, check-in, status). "Review bulk plan" becomes a primary button.
3. **Priority:** Medium. Owned by M3.

### Insights (`/ops/insights`): Medium

1. **Problem.** It is good. The theme list with bars is the best data display in the app. Weaknesses: "Up on last week" is small muted text that is easy to miss, the table duplicates the queue table styling at 13 px, and there are test-stamped titles.
2. **What should change.** Show the trend with an arrow icon and a state colour ("↑ Up on last week"). The insights API returns only a direction (`up`, `flat`, `down`), not last week's count, so no number is shown. The right-hand table uses the shared TicketTable.
3. **Priority:** Medium. Owned by M2.

### Exports (`/ops/exports`): Medium

Fine functionally. It gets the narrow container, the new type scale and a clear summary of what each format contains. Owned by M2.

### Supplier inbox and thread (`/supplier/…`): High (M3)

1. **Problem.** The thread is one 550 px card with a native "Message" select, a textarea and a washed-out Send. Recipients read as "Recipients · Azure Creek Hotel, Hotel contracting". There is no booking context (guest, dates, reference) next to the request.
2. **What should change.** Use a single-task layout: conversation identity and status at the top, then a booking context strip (reference, guest, dates, room), the request, the message history, and a docked reply with a segmented reply type (Message, Confirm, Propose alternative). Show a success confirmation after sending.
3. **Priority:** High. A judge who signs in as a hotel lands here. Owned by M3.

## Scores before the second pass

Scored 1–10 against the references in [02](02_VISUAL_REFERENCE_ANALYSIS.md), not against round 1.

| Screen | Score | Main reason |
|---|---|---|
| Homepage | 6 | Clean copy, weak first-screen composition, unreadable product shots on phones |
| Sign in | 5 | Demo path buried, ragged columns, very long on phones |
| App shell | 7 | Solid structure; type size and native select let it down |
| Overview | 5 | Flat tiles, no time dimension, big empty box |
| Queues | 5 | Equal-weight columns, placeholder text, tiny pills |
| Ticket workspace | 4 | Box stacking, native controls, buried facts |
| Assistant list | 2 | Raw IDs as titles; overflows on phones |
| Assistant session | 3 | Debug-console feel on the flagship screen |
| Approvals | 4 | Raw IDs, floating empty box |
| Disruptions | 5 | Narrow, disclosure-triangle actions |
| Bookings | 6 | Clean but generic |
| Insights | 7 | Best data display in the app |
| Supplier portal | 4 | Native select, no booking context, washed-out send |
| **Type and hierarchy (global)** | 3 | 15 px root, 11 px metadata, flat weights |
