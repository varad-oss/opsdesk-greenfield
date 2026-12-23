# 03 Second-pass design system

This document evolves the first-pass system ([../03_DESIGN_SYSTEM.md](../03_DESIGN_SYSTEM.md)) rather than replacing it. Inter Variable stays. The colours are now those of tbo.com, which replaced navy and teal on 23 Dec 2026: see [the decision](../../../../docs/adr/2026-12-23-m2-tbo-palette.md). The changes are to scale, hierarchy, surfaces and the way state is signalled.

## Principles

1. **Time is the headline.** In an ops desk the first question is always "what is late, and what is about to be". Time left gets the strongest typographic treatment on every screen that lists work. This is the one bold idea; see *Deadline board* below.
2. **One container per region.** Group with spacing, hairlines and tints, not nested borders. A bordered box inside a bordered box is a defect.
3. **Status is exceptional.** Show a coloured state only when it changes what someone does. "Open" on every row is noise. Past due on one row is signal.
4. **People-readable, always.** No raw IDs, enums or timestamps on screen. Every code has a label, every reference is the human one, and every empty value is a muted em dash.
5. **One primary action per area.** The rest are quieter. Destructive actions look destructive.
6. **Same frame, every page.** Same container widths, header structure, control heights and type steps.

## Colour

Tokens stay in `web/src/app/index.css` under `@theme`. Components never use raw hex or oklch values; a grep check enforces it. Values are given here in hex for review and are written as oklch in the CSS.

### Structure and surfaces

| Token | Hex | Use |
|---|---|---|
| `canvas` | `#F6F7F9` | App background |
| `surface` | `#FFFFFF` | Sidebar, top bar, and the one container per region |
| `sunken` | `#EEF0F4` | Wells: code, inline summaries, table header, hover |
| `line` | `#E5E8ED` | Hairlines and dividers |
| `line-strong` | `#808285` | Input borders and control outlines (3.85:1 on white) |
| `ink` | `#1E212C` | Text |
| `muted` | `#5F6168` | Secondary text |
| `band` / `band-line` | `#1F68C9` / `#5C96E2` | Blue areas on the public pages and sign-in, the user's chat bubble |
| `on-band` / `on-band-muted` | `#FFFFFF` / `#E3EEFD` | Text on a band |

### Brand

| Token | Hex | Use |
|---|---|---|
| `brand-blue` | `#307FE2` | The mark, large display text, artwork. No small text on it or in it. |
| `brand-orange` | `#F26B25` | The tick in the mark, the active menu marker, the timeline, artwork. **Never used for status or buttons.** |
| `brand-orange-soft` / `brand-orange-line` | `#FEF1EA` / `#FAD0BA` | The closing call to action on the homepage |

### Action

| Token | Hex | Use |
|---|---|---|
| `accent` | `#1F68C9` | Primary buttons, links, focus ring |
| `accent-strong` | `#1957AC` | Hover and pressed, text on `accent-soft` |
| `accent-soft` | `#EAF2FD` | Active menu item, selected rows and selected options |

### Semantic states

Each state has `fg` (text and icons), `bg` (tint) and `border`. `danger` is also a solid fill with white text. `warning-solid` is for bars and edges only, without text.

| State | fg | bg | border | solid | Use |
|---|---|---|---|---|---|
| `danger` | `#B42318` | `#FEF3F2` | `#FECDCA` | `#B42318` | Past due, P1, failed, destructive |
| `warning` | `#854D0E` | `#FFFAE8` | `#F7DD8B` | `#D97706` | At risk, P2, needs consent, waiting |
| `success` | `#067647` | `#ECFDF3` | `#ABEFC6` | — | Resolved, confirmed, verified |
| `info` | `#174F9C` | `#EAF2FD` | `#B9D4F6` | — | New, open, in progress, handed off |
| `neutral` | `#4A4D58` | `#F1F2F5` | `#D3D6DC` | — | Pending, paused, closed, P3 |
| `note` | ink | `#FFF9E5` | `#F3DB92` | — | Internal notes only |

`info` and `accent` are both blue. A state is a bordered tint; an action is a solid button or a link.

### Contrast (computed, WCAG 2.x)

| Pair | Ratio | Needs |
|---|---|---|
| ink / canvas | 14.96 | 4.5 |
| muted / canvas, surface, sunken | 5.77 / 6.18 / 5.42 | 4.5 |
| white / accent, band | 5.41 | 4.5 |
| accent / canvas, sunken | 5.05 / 4.74 | 4.5 |
| accent-strong / accent-soft | 6.21 | 4.5 |
| on-band-muted / band | 4.61 | 4.5 |
| danger fg / bg; white / danger solid | 6.05 / 6.57 | 4.5 |
| warning fg / bg | 6.55 | 4.5 |
| success fg / bg | 5.40 | 4.5 |
| info fg / bg | 7.07 | 4.5 |
| neutral fg / bg | 7.52 | 4.5 |
| brand-blue / surface (large text and artwork) | 3.99 | 3.0 |
| brand-orange / surface (markers and artwork) | 3.04 | 3.0 |
| warning-solid / surface (bars and edges) | 3.19 | 3.0 |
| line-strong / surface (control outline) | 3.85 | 3.0 |

## Type

The root goes back to **16 px**. One explicit scale, defined as tokens so the rest of Tailwind's sizes are not used by accident:

| Token | Size / line height | Weight | Use |
|---|---|---|---|
| `caption` | 12 / 16 | 500 | Table column headers, tiny meta. Sentence case. The floor: nothing renders smaller. |
| `meta` | 13 / 18 | 400–500 | Secondary line in rows: reference, agency, time |
| `body` | 14 / 20 | 400 | **App default.** Controls, table cells, rails |
| `reading` | 16 / 24 | 400 | Chat messages, ticket conversation, descriptions, marketing body |
| `title-sm` | 16 / 24 | 600 | Region titles inside a page (Details, Needs attention) |
| `title` | 20 / 28 | 600 | Section titles, dialog titles |
| `page` | 24 / 32 | 650 | Page H1, the same on every app page |
| `display-sm` / `display` / `display-lg` | 32 / 40 / 56 | 650–700, −0.02 em | Marketing only |

- **Weights:** 400, 500, 600 and 650. Inter Variable supports the 650 step, which gives H1s more weight than section titles without going to bold.
- **Numbers:** `tabular-nums` on every count, time, countdown, amount and reference.
- **Mono:** JetBrains Mono, through `@fontsource-variable/jetbrains-mono` (about 30 KB woff2, a free open-source font). It is used **only** inside `EntityRef` for booking and ticket references. It is never used for labels or headings.
- **Money:** amounts are right-aligned in tables. Paise and cents can be set at 0.85 em, as Mercury does, but only in the large summary figures, not in table cells.

## Space, size and shape

- **Spacing** is a 4 px scale: 4, 8, 12, 16, 20, 24, 32, 40, 48, 64. Regions inside a page are 32 apart and items inside a region 12–16 apart. No one-off margins.
- **Control heights:** small 32, default 36, large 44 for marketing and sign-in CTAs. Touch targets on phones are at least 40 (hit area).
- **Radii:** 6 for inputs, buttons and chips; 10 for containers; 14 for dialogs and marketing media; `full` for avatars and the status dot.
- **Icons** are lucide at 16 px in controls and rows and 20 px in region titles and empty states. No icon without a job.
- **Elevation:** none on in-page containers. `shadow-overlay` (0 8 24 / 12 % ink) for menus, popovers, dialogs and the floating marketing panels. `shadow-raised` (0 1 2 / 6 %) only for the consent card and the sticky composer.
- **Motion:** 150 ms ease-out for hover and focus, 200 ms for disclosure and panel collapse. `prefers-reduced-motion` is already respected globally. No entrance animations in the app.

## Layout

### App shell

- Sidebar: 240 px white with a hairline edge, collapsible to 64 px. Items are 14 px in 36 px rows, with group labels at 12 px `muted` in sentence case. Counts on Triage and At risk.
- Top bar: 56 px. Breadcrumb at 14 px, presence as a dot plus a menu, notifications, then the user.
- Content padding: 24 px from `md` up, 16 px on phones.

### PageContainer

| Size | Max width | Pages |
|---|---|---|
| `full` | none (fluid, 24 px gutters) | Queues, Browse, Insights, Approvals, Disruptions, ticket workspace, assistant session |
| `wide` | 1200 px | Overview, booking detail, agency tickets, supplier inbox |
| `narrow` | 760 px | Exports, sign-in form, agency new ticket, supplier thread, assistant list |

Containers are left-aligned to the content edge, not centred in the canvas. Centring is what made the page jump sideways between screens.

### PageHeader

Optional back link, then H1 (`page` step) with inline meta chips, then a one-sentence description in `body` muted. Actions sit on the right: one primary, with the rest secondary or in an overflow menu. Bottom margin 24.

### Marketing grid

12 columns, 1200 px max, 24 px gutters. Hero copy spans columns 1–5 and the product composition 6–12. Section padding is 96 px on desktop and 64 px on phones.

## Data formatting

| Thing | Rule | Component |
|---|---|---|
| Enums: status, request type, stage, policy key, operation state | Always shown through a label map. An unknown key falls back to sentence-case words (`refund_status` becomes "Refund status") and logs a dev warning. | `labelFor(kind, key)` in `@/design/labels` |
| Ticket, booking, refund and quote references | The human reference only (`OD-11040`, `TBOH-418230`, "Quote e02983f7"), mono, with copy on click. ULIDs never render. | `EntityRef` |
| Session titles | The first about 60 characters of the first agency message. Fallback: "Request from 22 Dec, 2:17 am". | M1's list, via `EntityRef kind="session"` |
| Empty values | A muted em dash with an `aria-label` and tooltip ("Not recorded") | `Empty` |
| Times | Relative within 24 h ("12 min ago", "in 3 h"), absolute in a tooltip. Absolute beyond 24 h ("21 Dec, 14:02"). | existing `formatTime` |
| SLA countdown | `2h 14m left`, `Past due 25h 46m`, in tabular figures and a fixed-width cell, live each minute | `SlaChip` / `Countdown` |
| Money | Always through `MoneyText`, never formatted in a feature | existing |

## Components

What changes in `web/src/design/`. The rule: add a component only when at least two screens need it. Variants stay small (no prop soup).

| Component | Change |
|---|---|
| `Button` | Sizes 32/36/44. Variants primary, secondary, ghost, danger and link. Disabled is neutral (`sunken` bg, `muted` text, no opacity trick) and accepts `disabledReason`, shown in a tooltip. |
| `Badge` | Becomes the neutral base for `StatusBadge`, `PriorityBadge` and `SlaChip`. Removed from places where it decorates (per-row "Open"). |
| `StatusBadge` | Icon plus label in the state colours. The ticket, operation, booking and session states are all mapped. |
| `PriorityBadge` | P1: `danger.solid` with an alert icon. P2: `warning` outline. P3: neutral text, no fill. |
| `SlaChip` / `Countdown` | Breached: solid danger with a clock icon. At risk: warning tint. On track: plain muted text, not a chip. |
| `EntityRef` | New. Mono reference with a copy button. Kinds: ticket, booking, refund, quote, session. |
| `Empty` | New. A muted em dash with an accessible label. |
| `EmptyState` | Rebuilt with `icon`, `title`, `description`, `action` and two sizes: `compact`, a one-line row for rails, and `regular`. No dashed borders. |
| `PageContainer` | New: full, wide and narrow. |
| `PageHeader` | Adds `back` and `meta`. The type steps move to the new scale. |
| `Section` | New. A titled region without a border (title-sm, optional action link, then content). Replaces most `Card` use inside pages. |
| `Panel` | The renamed `Card`: the one bordered container per region, with dividers between its sections. |
| `DescriptionList` | New. A GOV.UK-style summary list: label 13 px muted, value 14 px, optional inline action. |
| `Select` | New, on Radix Select: styled trigger, check marks and keyboard support. Replaces native selects in M2 screens. Offered to M1 and M3. |
| `Menu` | New, on Radix DropdownMenu, for `⋯` overflow actions and the presence menu. |
| `FileDrop` | New. A drop zone with type and size hints, a selected-file row and progress. |
| `Avatar` | New. Initials on a tint derived from the name. Used for owners, message authors and demo users. |
| `Stepper` | New. Done / current / upcoming / failed, horizontal or vertical, collapsible summary. Built for M1's agent stages. |
| `Disclosure` | New. A titled expandable region with a count, for evidence lists, technical details and the bulk plan. |
| `Tabs` | Gains a count badge per tab. Unchanged otherwise. |
| `Table` | 48 px rows, sticky header on a `sunken` tint, 12 px header text, whole-row link support, hover tint, focus ring on the row. |

## Signature: the deadline board

Departure boards are how travel already shows time pressure, and it's the one place OpsDesk gets visual personality.

- **Where:** the Overview strip, the first column of every queue, the ticket header, the at-risk rows on the homepage composition.
- **How:** the countdown sits in a fixed-width, right-aligned cell in tabular figures. A past-due row gets a 3 px solid danger bar at its left edge and a solid danger chip. At risk gets a warning tint, and on track is plain muted text. On the overview, the strip is one proportional bar of the unfinished tickets by state, with labelled segments that link to their queues.
- **Not:** no flip animation, LED fonts or yellow-on-black pastiche. The reference is the information design of a departure board, not its look.

## Anti-patterns to remove (checked in review)

- A bordered container nested inside another bordered container.
- Status badges on every row when the state is the normal one.
- Dashed boxes for empty states.
- Raw `<select>` or `<input type="file">` in M2 screens.
- `text-[11px]`, `text-xs` for anything but captions, or any font size outside the scale.
- `opacity-50` as the disabled style.
- Raw hex or oklch values in a component.
- Centred `max-w-*` page columns instead of `PageContainer`.
