# 07 — Frontend QA report and critical review

Checked 22 Dec 2026 against commit `ddb298d` plus the logo change, on the local stack (fresh seed, scripted model) and on staging (`https://opsdesk-tbo.duckdns.org`, running `56b716c`).

## Automated checks

| Check | Command (in `web/`) | Result |
|---|---|---|
| Unit and component tests | `npx vitest run` | 152 passed |
| Types | `npx tsc -b` | passed |
| Lint | `npm run lint` | passed |
| Production build | `npm run build` | passed |
| End-to-end (Playwright, real API and Postgres) | `e2e/` suite | 21 passed locally on `540d381`. CI `e2e` job passed on `2c720ae`, `56b716c` and `ddb298d` |
| CI (backend, migrations, contracts, security, ownership, clean-room) | GitHub Actions | all passed on `56b716c` |

## Responsive checks

Each page was opened and the document's sideways overflow measured (`scrollWidth − clientWidth`). Any element extending past the viewport outside a deliberate scroll container was also listed.

| Width | Pages | Result |
|---|---|---|
| 360 px | all 11 ops screens, ticket workspace, agency assistant / tickets / bookings / booking detail, supplier inbox | **0 px overflow everywhere except the agency assistant list: 41 px** (an unbroken session ID; M1, see below) |
| 390 px | all 11 ops screens, homepage, sign-in | 0 px |
| 1024 px | the same set as 360 | 0 px |
| 1440 px | all screens | 0 px. Screenshots in `screenshots/after/` |
| 768 / 1280 / 1920 px | sign-in, overview, triage (spot checks) | layout breakpoints behave as specified. No full sweep was done at these widths |

## Keyboard and accessibility

- The tab order on an ops page goes: Skip to content → brand → 11 sidebar links → Collapse sidebar → breadcrumb → presence → notifications → Sign out → page content. Every stop showed a 2 px solid focus outline (checked with `getComputedStyle` on each focused element).
- Landmarks: one `banner`, one `navigation "Main"`, one `main`, with the breadcrumb as `ol aria-label="Breadcrumb"`.
- The active page has `aria-current="page"`. Icon-only controls have labels. The drawer is a Radix dialog: focus is trapped and Escape closes it.
- Contrast was computed from the tokens (see `03_DESIGN_SYSTEM.md`). The lowest pair is muted on sunken at 5.7:1, which passes AA.
- **Not verified:** no test with a real screen reader (VoiceOver or NVDA), and no Windows high-contrast mode test.

## Issues found in other owners' screens (not changed by M2)

| Owner | Screen | Issue | Impact |
|---|---|---|---|
| M1 | Agency assistant list and session | Shows raw IDs: "ses_01MAES…" as the title, linked tickets as "tkt_01MAES…", status as `waiting_user`. The long ID causes 41 px overflow at 360 px. | An agency user sees database identifiers instead of a subject and readable status. |
| M1 | Assistant session header | Title is "Session ses_…". | Same as above. |
| M3 | Approvals | Shows `agy_mrl` (agency ID), `opn_…`, `cns_…`, `apr_…` IDs, "Open ticket tkt_10890", and "Awaiting Approval" in title case. | A manager approving money sees IDs instead of the agency name and ticket number. |
| M3 | Supplier inbox (mock mode only) | `VITE_MOCKS=true` has no handler for `/supplier-portal/inbox`, and the error shows the raw "Failed to fetch". | Only affects the mock dev mode. The real API works. The raw error text would also show for a real network failure. |
| M1 / M3 | Page headers | Supplier inbox, assistant and approvals use their own centred, narrow header style instead of `PageHeader`. | Small visual inconsistency between areas. |

## Critical review

Scored by walking each persona through the real app on the local stack (fresh data) and staging. Scores are for the product as it stands, including screens M2 does not own.

| Area | Score | Evidence and reasoning |
|---|---|---|
| First impression | 8 | `/` now explains the product in one line and shows the real workspace (previously a bare login form). |
| Brand identity | 8 | Was 6: the letter "O" in a square and a mismatched bell favicon. **Fixed:** a ticket-with-a-tick mark used in the sidebar, sign-in, homepage and favicon. Navy and teal used consistently. |
| Homepage communication | 8 | Portals, capabilities, a seven-step flow and safeguards, each written from what the code does. No invented customers or figures. |
| Navigation clarity | 8 | Grouped sidebar, breadcrumb, active marker, a drawer on phones. Previously 11 links in one wrapping row. |
| Information hierarchy | 8 | `PageHeader` on every M2 page. Overview leads with the situation sentence and the urgent list. |
| Dashboard usability | 8 | The ops lead sees past due / at risk counts that link to the queue, and the five most urgent tickets with owners. |
| Data presentation | **6** | Good on M2 screens (time-left first, labelled cards on phones). Pulled down by raw IDs on the M1 assistant list and M3 approvals (table above). **Not fixed here:** those files belong to M1 and M3. Needs their change. |
| Form and interaction quality | 8 | Sign-in has inline errors, show/hide, loading and server errors. Ticket reply and actions are unchanged and working (e2e journeys pass). |
| Responsive design | 8 | Was 5 (wrapping header, clipped tables). No overflow at 360 px except the M1 assistant list (41 px). |
| Accessibility | 8 | Skip link, landmarks, focus ring everywhere, computed contrast AA or better. No real screen-reader pass yet. |
| Consistency | **7** | M2 screens share one header and spacing system. M1/M3 screens keep their own header style (see above). **Not fixed here:** owners' files. |
| Professional polish | **7** | Shell, sign-in, homepage and queues are at a professional standard. Raw IDs and status codes on M1/M3 screens are the main remaining gap. |

### Below 8: what would raise them

1. **Data presentation, consistency, polish (M1, M3):** show agency names, ticket numbers and readable statuses instead of IDs. Use `PageHeader` on the assistant, approvals and supplier pages. Break long IDs (`break-all`) or hide them behind a "Details" disclosure. These are small, local changes in `features/assist` and `features/travel`, and need their owners.
2. **Accessibility (to keep it at 8 or above):** a VoiceOver pass over sign-in, triage and the ticket workspace.

## Data caveat for screenshots

Staging's database contains test tickets created by earlier live smoke runs (titles ending in long numbers, such as "…no reservation, 1797885853519"). The "before" screenshots come from staging (the old UI was only running there). The "after" screenshots come from a freshly seeded local stack running the same commit, so they show the clean demo data.
