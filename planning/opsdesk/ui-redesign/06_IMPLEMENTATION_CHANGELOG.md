# 06 — Implementation changelog

What changed in the frontend redesign, and why. Commits are on `feature/ops-platform` (M2) and were delivered to `main` by CI. No backend or API contract changed.

| Commit | Change | Why |
|---|---|---|
| `b9ec505` | Navy structure tokens added to `@theme` (`navy`, `navy-strong`, `navy-raised`, `navy-line`, `on-navy`, `on-navy-muted`, `accent-on-navy`). | The old UI was one flat light-teal plane, so nothing separated *where you are* from *what you work on*. Navy gives structure a colour of its own. |
| `2c720ae` | **App shell:** grouped, collapsible navy sidebar, mobile drawer, top bar with breadcrumb, presence, notifications, user and sign out, skip link. | The old shell was a single top row of up to 11 links that wrapped onto a second line at 1440 px (see `screenshots/before/triage-queue.webp`), had no grouping, and on phones squeezed every link into the header. |
| `2c720ae` | **Sign-in:** two-column layout with a product statement, inline empty-field errors, show/hide password, a way back to the homepage, compact demo users grouped by where they work, spinner on the button being used. | The old page was a bare form beside a large grid of 14 cards (brief, section 2), with no way back and no designed error state. |
| `2c720ae` | **`PageHeader`** in `@/design`, used by every M2 page. | Page headings, descriptions and actions were hand-built differently on each page. |
| `2c720ae` | **Overview** gains a one-line situation sentence and "Needs attention now" (five tickets closest to their deadline). | A lead's first question is what needs a human now (research: Flexport, Samsara, Netflix ranked list). |
| `2c720ae` | `01_100_WEBSITE_RESEARCH.md`. | Phase one of the brief. |
| `540d381` | **Public homepage** at `/` for signed-out visitors (hero with a real screenshot, three portals, capabilities, how it works, safeguards, try it). Signed-in visitors still go straight to their section. | `/` used to redirect straight to `/login`, so a first-time visitor saw a login form with no explanation of the product. |
| `56b716c` | **`Table stack`:** below 768 px each row becomes a card with labelled values. Used by the queues, agency tickets, escalations and insight theme tickets. | On phones the 8–9 column queue tables scrolled sideways, hiding time left and title behind each other. |
| `ddb298d` | Homepage screenshots retaken with the new shell. Docs 02–05. | The first homepage images were captured before the shell landed and showed the old top navigation. |
| (this commit) | **Logo mark:** a ticket with a tick, used in the sidebar, sign-in, homepage and favicon. Docs 06–07, before/after screenshots, README. | The letter "O" in a square said nothing about the product, and the favicon (a service bell) didn't match it. |

## Tests added

| Test | Checks |
|---|---|
| `app.test.tsx` — sidebar groups and header | Grouped nav, `aria-current` on the active page, the banner shows the area, page, name and role |
| `app.test.tsx` — collapse | Icon rail keeps link names, and the choice persists |
| `app.test.tsx` — mobile drawer | "Open menu" opens a dialog with the nav, which closes after a choice |
| `app.test.tsx` — sign-in | Empty-field errors, `aria-invalid`, Show/Hide password, a link home |
| `app.test.tsx` — demo picker | 14 buttons, three group headings, the synthetic-data notice |
| `overview.test.tsx` — situation and urgent list | The sentence, ticket links, "See all at-risk tickets" |
| `design/Table.test.tsx` | Stacked cells carry their column name |
| `app/home/HomePage.test.tsx` (M2 helper) | Homepage content, anchors, menu |
| `e2e/smoke/home.spec.ts` (M2 helper) | `/` shows the homepage, images load, anchors scroll, Explore the demo signs in, signed-in `/` redirects, no sideways scroll at 360 px |

## Not changed

- **M1 (`features/assist`)** and **M3 (`features/travel`)** source files. Their screens inherit the new shell, tokens and focus styles. Issues seen in them are listed in `07_FRONTEND_QA_REPORT.md` for their owners.
- Backend, API contracts, routes, roles, demo users, the demo password.
