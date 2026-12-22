# 03 — Design system

The visual system as built. Tokens live in `web/src/app/index.css` (`@theme`), components in `web/src/design/`. If this document and the code disagree, the code is right and this document needs fixing.

## Direction

A calm operations desk: **navy for structure, white for work, teal for action.** One typeface, one action colour, status colours used only for status. Real product screens instead of illustration. See `02_DESIGN_RESEARCH_SYNTHESIS.md` for why.

## Colour

All colours are OKLCH. Contrast ratios below were computed from the token values (WCAG 2.x relative luminance), not estimated.

| Token | Value | Use |
|---|---|---|
| `canvas` | `oklch(0.975 0.004 200)` | App and page background |
| `surface` | `oklch(1 0 0)` | Cards, tables, inputs |
| `sunken` | `oklch(0.955 0.006 200)` | Hover rows, avatars, wells |
| `line` | `oklch(0.895 0.008 200)` | Borders and dividers |
| `ink` | `oklch(0.24 0.025 210)` | Body text |
| `muted` | `oklch(0.48 0.02 210)` | Secondary text, labels |
| `accent` / `accent-strong` / `accent-soft` | teal 197° | The only action colour: primary buttons, links, active states |
| `ok` / `warn` / `danger` (+ `-soft`) | green / amber / red | Status only: SLA chips, status pills, errors |
| `navy` / `navy-strong` / `navy-raised` / `navy-line` | 245° | Structure: app sidebar, public hero, safeguards band, sign-in panel |
| `on-navy` / `on-navy-muted` / `accent-on-navy` | | Text and the active marker on navy |

| Pair | Ratio | WCAG |
|---|---|---|
| ink on canvas | 15.2 | AAA |
| muted on canvas / surface / sunken | 6.0 / 6.5 / 5.7 | AA |
| white on accent (primary button) | 7.8 | AAA |
| accent on accent-soft | 6.7 | AA |
| ok / warn / danger on their soft fills | 6.2 / 6.1 / 5.9 | AA |
| danger on surface (field errors) | 6.8 | AA |
| on-navy on navy | 14.2 | AAA |
| on-navy-muted on navy | 7.9 | AAA |
| accent-on-navy on navy (active marker, links) | 8.7 | AAA |

**Rules**
- Teal means "you can act here". Don't use it for decoration.
- Status colour always comes with words ("At risk, 25m left", "Past due"), never colour alone.
- Navy is for structure. Content that people read or edit never sits on navy inside the app.

## Typography

- **Family:** Inter Variable for everything. The figures in tables and tiles use `tabular-nums`.
- **Base:** 15 px body, `-webkit-font-smoothing: antialiased`.

| Role | Classes |
|---|---|
| Page title (h1) | `text-xl sm:text-2xl font-semibold tracking-tight` |
| Section title (h2) | `font-semibold` (16 px) |
| Body | `text-sm` / 15 px |
| Meta, labels, captions | `text-xs text-muted` |
| Big number in a tile | `text-2xl font-semibold tabular-nums` |
| Public hero | `text-4xl sm:text-5xl font-semibold tracking-tight text-balance` |

Sentence case everywhere. No all-caps labels and no eyebrow labels above headings.

## Spacing and layout

- 4 px base (Tailwind scale). Common steps: 6 (24 px) between page sections, 3–4 inside cards.
- App content is capped at `max-w-[1440px]` with `px-4 sm:px-6 lg:px-8` gutters.
- Page anatomy: `PageHeader` (title, one-line description, actions on the right) → sections, each with an h2 → content.
- Sidebar 240 px (`w-60`), or 64 px collapsed. Top bar 56 px, sticky.
- Breakpoints: `md` 768 px (tables become cards), `lg` 1024 px (sidebar appears and the sign-in page splits into two columns), `xl` 1280 px.

## Components (`@/design`)

| Component | Rules |
|---|---|
| `Button` | Variants `primary` (teal), `secondary` (outlined), `ghost`, `danger`; sizes `sm`, `md`, `icon`. Label is a verb. One primary per area. `icon` size needs an `aria-label`. |
| `Input`, `Textarea`, `Select` | Always with a visible `<label>`. Errors sit under the field in `text-danger`, with `aria-invalid` and `aria-describedby`. |
| `Card` (+ Header/Title/Content) | White surface, 1 px line border, `rounded-lg`. No shadows stacked on shadows. |
| `PageHeader` | Every app page. h1, one-sentence description, actions on the right (wraps under on phones). |
| `Table`, `TableHead`, `TableRow`, `TableCell` | `stack` turns rows into cards below 768 px. Give each cell a `label` (its column name), and mark the title cell `lead` so it spans the card. |
| `Tabs` | Only for views of one object (Conversation / History / Agent trace). Never as site navigation. |
| `Dialog` | Radix. Has a title, and closes on Escape and on its close button. |
| `Badge` | Tone `neutral / accent / ok / warn / danger`. |
| `StatusPill`, `SlaChip`, `MoneyText`, `SourceChip` | Domain components: ticket status, time left with words, money in the booking currency, where a fact came from. |
| `EmptyState` | A title plus how items arrive here. |
| `Skeleton` | The shape of the content that is loading. |
| `Tooltip`, `Toaster` | Supplementary only. Nothing important lives only in a tooltip. |

## Navigation shell (`web/src/app/layouts.tsx`)

- The navy sidebar holds the brand, the section name, and grouped links (**Queues**, **Bookings and decisions**, **Reporting**). The active link gets `aria-current="page"`, a lighter background and a 3 px teal-on-navy bar. "Collapse sidebar" turns it into an icon rail (with `title` tooltips), and the choice is saved in `localStorage`.
- The top bar holds the breadcrumb (`ol aria-label="Breadcrumb"`), presence (ops), notifications, the user's initials, name and role, and **Sign out**.
- Below 1024 px, "Open menu" opens the same links in a drawer that closes after a choice.
- "Skip to content" is the first focus stop, and `main#main` is focusable.

## Focus, motion and states

- A global `:focus-visible` ring (2 px accent, 2 px offset), with a teal-on-navy ring on navy.
- `prefers-reduced-motion` turns off animation and transitions. Spinners use `motion-reduce:animate-none`.
- Every data area has four designed states: **loading** (skeleton), **empty** (EmptyState with what to do), **error** (LoadError with Retry), and **content**.

## Imagery

Only real screenshots of OpsDesk, each captioned "Synthetic demo data". No stock photos, illustrations, customer logos or testimonials.
