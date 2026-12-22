# 04 — Information architecture

How the public site, sign-in and the three role areas fit together. Routes come from `web/src/app/router.tsx` and the `routes` arrays in `web/src/features/{ops,assist,travel}/index.ts`.

## Entry points

| Address | Signed out | Signed in |
|---|---|---|
| `/` | Public homepage | Redirect to the user's own section (`/ops/…`, `/agency/…`, `/supplier/…`) |
| `/login` | Sign in plus demo users | Redirect to the section, or back to the page they were sent from |
| Any app page | Redirect to `/login`, remembering the page | The page, if their role may see it. Otherwise "not found" |

Before this redesign, `/` sent everyone who was signed out straight to `/login`. There was no public explanation of the product.

## Public homepage (`/`)

Header: brand, in-page links **Product · Capabilities · How it works · Security**, **Sign in**, and **Explore the demo** (both go to `/login`). On phones the in-page links sit behind a **Menu** button.

| Section | Anchor | Content |
|---|---|---|
| Hero | — | What OpsDesk is in one line, two actions, a real screenshot of the ticket workspace |
| Three portals around one ticket | `#product` | Agency portal, operations console, supplier portal, plus a showcase of four real screens |
| What is in the demo today | `#capabilities` | Three groups: Run the desk / Resolve with evidence / Control and visibility |
| From a booking problem to a verified fix | `#how-it-works` | Seven numbered steps |
| Safeguards | `#security` | Seven safeguards, each stating what the code does |
| Try it | — | Closing call to action to the demo |

Every claim on the page is written in `web/src/app/home/content.ts`, with a rule at the top: describe only what the code does today.

## Sign-in (`/login`)

- **Left (navy, lg and up; a header band on phones):** Back to OpsDesk home, the brand, a one-line statement, what each portal is for, and the synthetic-data notice.
- **Right:** "Sign in" (email, password with Show/Hide, submit), then **Demo users**: 14 one-click people in three groups, Travel agencies (4), TBO operations (8) and Suppliers (2), each with a name and a one-line note.

## Role areas

Navigation is generated from the route list, so a role only ever sees links it is allowed to open.

### Operations (`/ops`) — `ops_agent`, `escalation_manager`, `ops_lead`, `admin`

| Group | Screen | Path | Who |
|---|---|---|---|
| — | Overview | `/ops/overview` | escalation manager, ops lead, admin |
| Queues | Triage | `/ops/triage` | all staff |
| | My queue | `/ops/mine` | all staff |
| | At risk | `/ops/at-risk` | all staff |
| | Escalations | `/ops/escalations` | escalation manager, ops lead, admin |
| Bookings and decisions | Browse | `/ops/browse` | all staff |
| | Approvals | `/ops/approvals` | escalation manager, ops lead |
| | Disruptions | `/ops/disruptions` | all staff |
| Reporting | Insights | `/ops/insights` | escalation manager, ops lead, admin |
| | Exports | `/ops/exports` | all staff |
| | Agent evals | `/ops/evals` | all staff |

Detail pages (not in the sidebar, named in the breadcrumb): `/ops/tickets/:ticketId` (Ticket) and `/ops/agent/runs/:runId` (Agent run).

### Agency portal (`/agency`) — `agency_user`

| Screen | Path |
|---|---|
| Assistant | `/agency/assist` (and `/agency/assist/:sessionId`) |
| Tickets | `/agency/tickets` (and `/agency/tickets/:ticketId`) |
| Bookings | `/agency/bookings` (and `/agency/bookings/:bookingRef`) |

### Supplier portal (`/supplier`) — `supplier`

| Screen | Path |
|---|---|
| Inbox | `/supplier/inbox` |
| Conversation | `/supplier/threads/:sideConversationId` |

## Shell rules

- One `navigation "Main"` per page (the sidebar, or the drawer when it is open, never both).
- The top bar says where you are (a breadcrumb: section / page) and who you are (name and role).
- Sidebar groups appear only when they have a link for this role. Screens that fit no group fall into "More".
- Feature owners add a screen by adding a route with `nav: { label, section, order }`. The shell picks it up. An icon and group can be added in `layouts.tsx`.
