# 00 Second-pass plan

This plan combines two briefs: the *UI/UX overhaul* prompt and *Second-pass frontend redesign*. The first asks for `design-audit/PLAN.md` and a pause before phase 1. The second asks for this `second-pass/` folder. Everything lives here so that the redesign record stays in one place, under a path M2 owns.

Read first:
- [01 Critical visual audit](01_CRITICAL_VISUAL_AUDIT.md): what is wrong, per screen, with priorities and honest scores.
- [02 Visual reference analysis](02_VISUAL_REFERENCE_ANALYSIS.md): what 22 rendered products showed and what we take from each.
- [03 Second-pass design system](03_SECOND_PASS_DESIGN_SYSTEM.md): tokens, scale, layout, components and the deadline-board idea.
- Before screenshots: [`screenshots/before/`](screenshots/before/). Staging at `22ca3ec`, 1440×900 and 375×812, every route. The full-page homepage captures show blank boxes below the hero because the images lazy-load; the `home-first-screen-*` files show the real first screen.

## Scope rules

- **No change to** behaviour, routes, API contracts, permissions, data models, agent orchestration, tool permissions, consent or execution safeguards.
- **No invented data.** Every count on screen comes from an endpoint we already call. Where a brief suggests a number we don't have (for example "delta against yesterday" on the KPI tiles), it is left out and noted.
- Workstream ownership holds. Who does what is set out under *Who builds what* below.
- Commit after each phase. CI and e2e must be green before each push, and staging is redeployed at the end of phases 4, 6 and 8.

## Phases

Each phase ends with the same visual acceptance step: build, capture the same routes at the same sizes, compare, fix, run tests.

### Phase 1: tokens and type (M2)

- Root font back to 16 px. Add the type tokens from 03 and remove the stray sizes (`text-[11px]`, `text-[1.05rem]`). Map today's `text-xs` and `text-sm` uses onto `caption`, `meta` and `body`.
- Add the semantic state tokens (`danger`, `warning`, `success`, `info`, `neutral`, `note`, each with fg, bg, border and solid), plus `line-strong`, the shadows and the radii.
- Add JetBrains Mono for references.
- Add a lint check (a script in `scripts/`, run in CI) that fails on raw hex or oklch values in `web/src/**/*.tsx` and on font-size classes outside the scale.
- **Risk:** at a 16 px root every rem-based size grows by 6.7 %. Layouts are checked at all 7 widths in phase 7.

### Phase 2: shared components (M2)

Build or rework, with unit tests: `Button` (neutral disabled with `disabledReason`), `StatusBadge`, `PriorityBadge`, `SlaChip`/`Countdown`, `EntityRef`, `Empty`, `EmptyState` (compact and regular), `PageContainer`, `PageHeader` (back, meta), `Section`, `Panel`, `DescriptionList`, `Select`, `Menu`, `FileDrop`, `Avatar`, `Stepper`, `Disclosure`, `Table` (48 px rows, sticky header, row link) and `Tabs` with counts.

Built on the `radix-ui` package already installed. No new UI kit.

### Phase 3: data formatting (M2 builds it; each owner wires it in)

- `@/design/labels`: one label map for ticket status, request type, SLA state, operation state, consent state, booking status, assistant session status, agent stage (in the 10 plain-language steps from brief 2 §8) and policy keys. An unknown key falls back to sentence case and logs a dev warning.
- `EntityRef` everywhere an ID appears in M2 screens.
- Em dash for empty values in M2 screens ("Not set", "None", "None recorded", "Nobody yet").

### Phase 4: app screens owned by M2

Order follows the audit priorities:

1. **Overview:** the deadline board, ranked "Needs attention now", a "Waiting on you" column (escalations and approvals counts), and the compact assistant line.
2. **Queues** (Triage, My queue, At risk, Browse, Escalations): one `TicketTable`, a toolbar (search plus filters on loaded rows, or server filters where the API has them), a summary strip, a low-volume note, and counts in the sidebar.
3. **Ticket workspace frame:** header with one state-driven primary and a `⋯` menu, a key-facts strip, a docked composer with a Reply / Internal note switch, a styled saved-reply `Select`, the details `DescriptionList` with inline Change, and the rail as one `Panel`. Operations and Side conversations become tabs with counts.
4. **Agency tickets and agency ticket:** `TicketTable` agency variant, em dashes, 25-row pages.
5. **Insights and Exports:** a trend arrow with a state colour (the API gives a direction only), the shared table, the narrow container for Exports.
6. **Shell:** presence dot plus menu, 56 px top bar, counts.

### Phase 5: marketing and sign in (M2)

- **Homepage:** split hero with a legible product composition (the workspace, one floating consent card, one SLA chip); about a 25-word description; 6 capabilities in place of 15; deliberate section rhythm; safeguards on a dark band; a cropped phone hero. New crops are taken from a fresh local stack and annotated with one or two callouts each.
- **Sign in:** "Try the demo" first, with three role cards, the people for the chosen role (one marked as the recommended start) and an **Enter demo** button. "Sign in with email" second. The brand panel is vertically centred. Every identity and the existing sign-in calls are kept.
- On the "Try as an agency / ops / hotel" deep links from brief 1: they are possible as links to `/login?role=agency` that preselect the role. They would **not** sign in automatically, because the demo button flow is the existing auth behaviour.

### Phase 6: M1 and M3 screens

See *Who builds what*. These are the agency assistant (list, session, investigation board, consent card, stepper, evidence and technical trace), approvals, disruptions, bookings and booking detail, the supplier inbox and thread, and the operations, side-conversation and documents slots in the ticket rail.

### Phase 7: responsive and accessibility (M2 for the tests; fixes by each owner)

- A sweep at 360, 390, 768, 1024, 1280, 1440 and 1920. It checks `scrollWidth`, and also looks at each screenshot for clipping, overlap and unreadable text, as brief 2 §11 asks.
- **New Playwright crawl** (`e2e/smoke/presentation.spec.ts`) over every route for each demo role. It fails on:
  - `\b(ses|tkt|doc|agy|op|cns)_[0-9A-Za-z]{8,}\b`
  - `\b[a-z]+_[a-z_]+\b` in visible text, with an allowlist
  - `\b1[0-9]{12}\b`
  - computed font sizes outside {12, 13, 14, 16, 20, 24, 32, 40, 56}
  - `scrollWidth > innerWidth` at 375.
- **axe** via `@axe-core/playwright`, a new dev dependency (free, MIT-licensed, test-only). Zero serious or critical violations.
- Touch targets at least 40 px on phones, and one focus-ring token.

### Phase 8: verification and record

- After screenshots of the same routes at the same sizes go in `screenshots/after/`, with before/after pairs for the homepage, sign in, overview, triage, ticket workspace, assistant investigation, approvals, the supplier portal and the phone versions.
- `04_SECOND_PASS_IMPLEMENTATION_LOG.md` records what changed, phase by phase, with commits.
- `05_SECOND_PASS_VISUAL_QA.md` holds an honest score per screen against the "before" scores in 01, what still looks wrong, and the before/after table brief 1 asks for.
- Typecheck, lint, unit tests, e2e and CI all green. Staging is redeployed.

## Who builds what

| Area | Owner | Files |
|---|---|---|
| Tokens, design components, labels, shell, home, sign in, overview, queues, ticket workspace frame, agency tickets, insights, exports, presentation crawl, docs | **M2 (this machine)** | `web/src/app/**`, `web/src/design/**`, `web/src/features/ops/**`, `e2e/smoke/**`, `planning/opsdesk/ui-redesign/**` |
| Assistant list and session, investigation board, consent card, agent stepper, evidence, technical trace, evals page | **M1** | `web/src/features/assist/**` |
| Approvals, disruptions, bookings, booking detail, supplier inbox and thread, operations, side conversations, documents, quote details | **M3** | `web/src/features/travel/**`, `web/src/api/fixtures/travel/**` |

Issues [#79](https://github.com/varad-oss/opsdesk-greenfield/issues/79) (M1) and [#80](https://github.com/varad-oss/opsdesk-greenfield/issues/80) (M3) were posted earlier today. Both are still open, with no comments. The flagship assistant screen is entirely M1's. The ownership check allows a cross-workstream commit only with the trailer `Approved: cross-ownership-approved`, which the Integration Owner (M2) can add. **Whether M2 uses that is the user's decision; see below.**

## Backend and seed changes recommended, not made

| Change | Why | Owner |
|---|---|---|
| Reset the staging database to the clean seed, and stop running write-making e2e journeys against staging | The test-stamped titles and near-duplicates come from `Date.now()` in `e2e/journeys/*.spec.ts`, `e2e/ops/*.spec.ts` and `e2e/travel/documents_upload_analysis.spec.ts`, from runs pointed at staging. The seed itself is clean. | M2 (infra), with your approval: it deletes staging data |
| A `make reset-demo` target that drops and re-seeds a database | So the public demo can be returned to a curated state before judging | M2 (`infra/`, `Makefile`) |
| A session `title` field on assistant sessions, set from the first message | Lets the list show a human title without the client re-reading messages | M1, as a contract change (CCR); not needed if M1 derives it on the client |
| Agency name and ticket number on the approvals payload | Saves N extra lookups; the client can join today via `/api/v1/agencies` | M3, optional |

## Out of scope

- Dark mode. It is not requested, and the tokens would allow it later.
- Changing the font family. Brief 2 says keep Inter unless research says otherwise, and it does not.
- A KPI "delta against yesterday". There is no historical SLA endpoint, so showing one would mean inventing data.
- Sparkline trends and "N on last week" numbers on Insights. The insights API returns this week's count and a direction (`up`, `flat`, `down`) only, so the redesign shows the direction with an arrow.

## Decisions needed before phase 1

1. **M1 and M3 screens:** may M2 make the presentation-only changes in `features/assist/**` and `features/travel/**` itself, using the `cross-ownership-approved` trailer? The alternative is to keep issuing work to M1 and M3, which leaves the flagship screen at the mercy of their availability two days before submission.
2. **Staging data:** may I reset the staging database to the clean seed? This deletes every ticket created by test runs.
3. **Go-ahead** to start phase 1.
