# 05 Second-pass visual QA

The "before" scores come from [01](01_CRITICAL_VISUAL_AUDIT.md). Both columns are scored 1–10 against the production products in [02](02_VISUAL_REFERENCE_ANALYSIS.md), not against round 1. Screenshots were taken locally on 22 Dec from a freshly seeded database at 1440×900 and 375×812, after one run of the flagship assistant flow.

## Scores

| Screen | Before | After | Why, and what still holds it back |
|---|---|---|---|
| Homepage | 6 | 7 | The split hero shows the real workspace and the copy is short. The crop is mostly sidebar at 1440, and on phones the product shot starts below the fold |
| Sign in | 5 | 8 | The demo path comes first, three roles, one clear button. The email form is unchanged and plain |
| App shell | 7 | 7 | Unchanged apart from type size. The presence menu and sidebar counts from the plan were not done |
| Overview | 5 | 8 | The deadline board gives the time dimension at a glance, with a ranked list and decision counts. The assistant panel is empty until an evaluation has run |
| Queues | 5 | 7 | The title is the row and the time-left chip leads. Search and filters from the plan were not added |
| Ticket workspace | 4 | 7 | Header facts, one primary action, tabs instead of stacked boxes. The rail is still five separate cards, and the `⋯` menu from the plan is not in use |
| Assistant list | 2 | 7 | Human titles and words for status. It is a short list with a lot of empty page around it |
| Assistant conversation | 3 | 6 | Plain stepper, numbered issues, readable consent card, no raw IDs. Two things still hurt: the assistant's first reply is one long paragraph, and after a reload an approved change shows as needing approval (a logic bug in M1's board state, see below) |
| Approvals | 4 | 6 | Agency name, words, local times. Still a single generic card; "Refresh" floats under the description |
| Disruptions | 5 | 5 | Only the heading and badge tones changed. The narrow alert list and the triangle disclosures remain |
| Bookings | 6 | 6 | Labels and a real header on the booking page. Otherwise unchanged |
| Insights | 7 | 7 | Type size only |
| Supplier portal | 4 | 6 | The reply type is labelled and readable on a phone. There is still no booking context beside the thread |
| **Type and hierarchy (global)** | 3 | 8 | A 16 px root, one scale enforced by lint and by the crawl, and one heading style on every page |

Nothing is scored 9 or 10. The work brought the worst screens up to a consistent, legible baseline, but it did not redesign every screen to reference quality.

## What the automated checks say

`e2e/smoke/presentation.spec.ts`, 28 tests (4 roles × 7 widths) over 21 screens:

- **No internal IDs, bare ULIDs, enum codes, or raw or ISO timestamps** on any screen. A supplier reference built from a ULID (`CNX-01…`) is allowed, because it is the supplier's own reference. Shortening it is listed as a backend recommendation in [04](04_SECOND_PASS_IMPLEMENTATION_LOG.md).
- **Every visible text size is on the scale**, at every width.
- **No sideways scrolling** at 360, 390, 768, 1024, 1280, 1440 or 1920 px.
- **Zero serious or critical axe violations** (WCAG 2.1 A and AA). Moderate and minor findings are not gated and were not reviewed one by one.
- The checks were proved to fire by planting each kind of problem on a page first.

Limits of the crawl:

- On a fresh seed in CI, no assistant conversation exists yet, so the conversation page is skipped there. It is covered locally after the flagship flow has run.
- It reads text, sizes and widths. It does not judge spacing, alignment or whether something looks good. That is what the screenshots below are for.

## Still wrong

1. **An approved change shows as pending after a reload** (assistant conversation). The API returns the consent as `approved` and the operation as `verified`, yet the card offers Approve and Decline again, and the issue says "Waiting for you". Cause: `features/assist/board.ts` lets the replayed `consent.requested` event overwrite the session view. This is M1's logic, so it was not changed under the presentation-only permission.
2. **The assistant's reply is a wall of text.** It is the model's own message; splitting it per issue would mean changing what the agent writes.
3. **Ticket workspace rail:** the escalation, details, agent brief, copilot and documents are five stacked cards, where the plan called for one panel.
4. **Disruptions** was barely touched.
5. **Supplier thread** has no booking or guest context. The data exists in the ticket but not in the supplier's view, which may be deliberate for privacy, so it was left alone.
6. **Homepage hero crop.** At 1440 the crop shows more sidebar than ticket.

## Before and after

All paths are relative to this folder. Desktop is 1440×900, mobile 375×812, full page.

| Screen | Before | After |
|---|---|---|
| Homepage, first screen | [desktop](screenshots/before/home-first-screen-desktop.webp) · [mobile](screenshots/before/home-first-screen-mobile.webp) | [desktop](screenshots/after/home-first-screen-desktop.webp) · [mobile](screenshots/after/home-first-screen-mobile.webp) |
| Sign in | [desktop](screenshots/before/login-desktop.webp) · [mobile](screenshots/before/login-mobile.webp) | [desktop](screenshots/after/login-desktop.webp) · [mobile](screenshots/after/login-mobile.webp) |
| Overview | [desktop](screenshots/before/ops-overview-desktop.webp) · [mobile](screenshots/before/ops-overview-mobile.webp) | [desktop](screenshots/after/ops-overview-desktop.webp) · [mobile](screenshots/after/ops-overview-mobile.webp) |
| Triage | [desktop](screenshots/before/ops-triage-desktop.webp) · [mobile](screenshots/before/ops-triage-mobile.webp) | [desktop](screenshots/after/ops-triage-desktop.webp) · [mobile](screenshots/after/ops-triage-mobile.webp) |
| At risk | [desktop](screenshots/before/ops-at-risk-desktop.webp) · [mobile](screenshots/before/ops-at-risk-mobile.webp) | [desktop](screenshots/after/ops-at-risk-desktop.webp) · [mobile](screenshots/after/ops-at-risk-mobile.webp) |
| Ticket workspace | [desktop](screenshots/before/ops-ticket-tab1-desktop.webp) · [mobile](screenshots/before/ops-ticket-tab1-mobile.webp) | [desktop](screenshots/after/ops-ticket-tab1-desktop.webp) · [mobile](screenshots/after/ops-ticket-tab1-mobile.webp) |
| Assistant list | [desktop](screenshots/before/agency-assist-desktop.webp) · [mobile](screenshots/before/agency-assist-mobile.webp) | [desktop](screenshots/after/agency-assist-desktop.webp) · [mobile](screenshots/after/agency-assist-mobile.webp) |
| Assistant conversation | [desktop](screenshots/before/agency-session-desktop.webp) · [mobile](screenshots/before/agency-session-mobile.webp) | [desktop](screenshots/after/agency-session-desktop.webp) · [mobile](screenshots/after/agency-session-mobile.webp) |
| Approvals | [desktop](screenshots/before/ops-approvals-desktop.webp) · [mobile](screenshots/before/ops-approvals-mobile.webp) | [desktop](screenshots/after/ops-approvals-desktop.webp) · [mobile](screenshots/after/ops-approvals-mobile.webp) |
| Disruptions | [desktop](screenshots/before/ops-disruptions-desktop.webp) · [mobile](screenshots/before/ops-disruptions-mobile.webp) | [desktop](screenshots/after/ops-disruptions-desktop.webp) · [mobile](screenshots/after/ops-disruptions-mobile.webp) |
| Agency tickets | [desktop](screenshots/before/agency-tickets-desktop.webp) · [mobile](screenshots/before/agency-tickets-mobile.webp) | [desktop](screenshots/after/agency-tickets-desktop.webp) · [mobile](screenshots/after/agency-tickets-mobile.webp) |
| Booking | [desktop](screenshots/before/agency-booking-desktop.webp) · [mobile](screenshots/before/agency-booking-mobile.webp) | [desktop](screenshots/after/agency-booking-desktop.webp) · [mobile](screenshots/after/agency-booking-mobile.webp) |
| Supplier inbox | [desktop](screenshots/before/supplier-inbox-desktop.webp) · [mobile](screenshots/before/supplier-inbox-mobile.webp) | [desktop](screenshots/after/supplier-inbox-desktop.webp) · [mobile](screenshots/after/supplier-inbox-mobile.webp) |
| Supplier thread | [desktop](screenshots/before/supplier-thread-desktop.webp) · [mobile](screenshots/before/supplier-thread-mobile.webp) | [desktop](screenshots/after/supplier-thread-desktop.webp) · [mobile](screenshots/after/supplier-thread-mobile.webp) |
| Insights | [desktop](screenshots/before/ops-insights-desktop.webp) · [mobile](screenshots/before/ops-insights-mobile.webp) | [desktop](screenshots/after/ops-insights-desktop.webp) · [mobile](screenshots/after/ops-insights-mobile.webp) |

The before and after assistant conversations are different runs: the before run declined the consent, and the after run is mid-flow, waiting for approval. Same message, same bookings.

## Brief 1 checklist

| Requirement | Status |
|---|---|
| No raw ULIDs, enums or timestamps on screen | Done, enforced by the crawl |
| 16 px root and one type scale | Done, enforced by lint and the crawl |
| `PageContainer` and `PageHeader` | Done; every page heading shares one style |
| Semantic state tokens | Done |
| `StatusBadge`, `PriorityBadge` (P1 solid red) | Done |
| `EntityRef`, em-dash empties, `EmptyState` | Done |
| Playwright crawl for IDs, enums, timestamps and a font-size allowlist | Done, at 7 widths |
| axe clean, no overflow at 375 | Zero serious or critical findings; no overflow at 360–1920 |
| Backend and seed changes recommended, not made | [04](04_SECOND_PASS_IMPLEMENTATION_LOG.md), last section |
