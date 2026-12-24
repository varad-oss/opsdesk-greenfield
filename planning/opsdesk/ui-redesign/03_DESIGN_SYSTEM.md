# 03 — Design system

The visual system as built. Tokens live in `web/src/app/index.css` (`@theme`), components in `web/src/design/`. If this document and the code disagree, the code is right and this document needs fixing.

## Direction

A calm operations desk: **white for structure and work, TBO blue for action, TBO orange as an accent.** One typeface, one action colour, status colours used only for status. Real product screens instead of illustration. See `02_DESIGN_RESEARCH_SYNTHESIS.md` for why.

## Colour

The colours are those of tbo.com ([decision](../../../docs/adr/2026-12-23-m2-tbo-palette.md)). Every token, its hex value and its contrast ratio is in [the second-pass document](second-pass/03_SECOND_PASS_DESIGN_SYSTEM.md#colour).

**Rules**
- Solid blue and blue links mean "you can act here". Don't use them for decoration.
- Orange marks the brand and your place in the menu. It is never a status or a button.
- Status colour always comes with words ("At risk, 25m left", "Past due"), never colour alone.
- Full blue bands are for the public pages and sign-in. Content that people read or edit in the app sits on white.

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
| `Button` | Variants `primary` (blue), `secondary` (outlined), `ghost`, `danger`; sizes `sm`, `md`, `icon`. Label is a verb. One primary per area. `icon` size needs an `aria-label`. |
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

- The white sidebar holds the brand, the section name, and grouped links (**Queues**, **Bookings and decisions**, **Reporting**). The active link gets `aria-current="page"`, a pale blue background and a 3 px orange bar. "Collapse sidebar" turns it into an icon rail (with `title` tooltips), and the choice is saved in `localStorage`.
- The top bar holds the breadcrumb (`ol aria-label="Breadcrumb"`), presence (ops), notifications, the user's initials, name and role, and **Sign out**.
- Below 1024 px, "Open menu" opens the same links in a drawer that closes after a choice.
- "Skip to content" is the first focus stop, and `main#main` is focusable.

## Focus, motion and states

- A global `:focus-visible` ring (2 px accent, 2 px offset), white on blue bands.
- `prefers-reduced-motion` turns off animation and transitions. Spinners use `motion-reduce:animate-none`.
- Every data area has four designed states: **loading** (skeleton), **empty** (EmptyState with what to do), **error** (LoadError with Retry), and **content**.

## Imagery

Only real screenshots of OpsDesk, each captioned "Synthetic demo data". No stock photos, illustrations, customer logos or testimonials.
