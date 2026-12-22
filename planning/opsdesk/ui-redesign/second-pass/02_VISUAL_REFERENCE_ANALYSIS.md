# 02 Visual reference analysis

The first pass's 100-site study read markup and text. This pass looked at rendered pages. Each site was loaded in Chromium on 22 December 2026 at 1440×900 and 390×844. For eleven sites I also took a long capture (up to 7,000 px) to see the product imagery further down the page. Mercury's public demo app was opened at its dashboard and transactions pages, at desktop and phone sizes.

The captures are not committed to this repository; they are other companies' material. Each entry links the page that was inspected. Anyone can reopen it to check the observation.

## What was inspected

| # | Product | Page(s) inspected | Desktop | Phone | Product UI visible? |
|---|---|---|---|---|---|
| 1 | Linear | linear.app, linear.app/method | ✓ | ✓ | Yes: issue view in the hero, workbench, autopilot panel |
| 2 | Ramp | ramp.com (long capture) | ✓ | ✓ | Yes: bill capture, payments table, forecast, vendor renewals |
| 3 | Stripe | stripe.com, docs.stripe.com/dashboard/basics | ✓ | ✓ | Partly: checkout, billing meter; docs layout |
| 4 | Mercury | mercury.com, **demo.mercury.com/dashboard**, **/transactions** | ✓ | ✓ | **Yes, a working product** |
| 5 | Brex | brex.com | ✓ | ✓ | Partly: phone and card renders, travel card |
| 6 | Flexport | flexport.com (long capture) | ✓ | ✓ | Yes: shipment overview with map and exception counts |
| 7 | Intercom | intercom.com, /helpdesk (long capture), /fin | ✓ | ✓ | Yes: inbox, conversation, Copilot panel |
| 8 | Front | front.com (long capture) | ✓ | ✓ | Yes: inbox, assign menu, approval card, weekly summary |
| 9 | Zendesk | zendesk.com | ✓ | ✓ | Partly: floating AI-agent message cards over a photo |
| 10 | Notion | notion.com | ✓ | ✓ | Yes: document in a window frame |
| 11 | Vercel | vercel.com | ✓ | ✓ | Partly: AI chat panel |
| 12 | Datadog | datadoghq.com | ✓ | ✓ | Yes: tilted dashboard collage |
| 13 | Samsara | samsara.com | ✓ | ✓ | No (hero only; the rest did not render headless) |
| 14 | Atlassian | atlassian.com/software/jira/service-management | ✓ | ✓ | Yes: help-centre portal |
| 15 | Shopify | shopify.com | ✓ | ✓ | Partly: storefront tiles |
| 16 | ServiceNow | servicenow.com | ✗ | ✗ | **Blocked:** the CDN refused the automated browser |
| 17 | Airwallex | airwallex.com | ✗ (blank) | ✓ | Partly: laptop and phone dashboard on mobile |
| 18 | Wise | wise.com | ✓ | ✓ | Partly: phone app in a photo |
| 19 | Retool | retool.com | ✓ | ✓ | Yes: an app gallery of 12 dashboards |
| 20 | Raycast | raycast.com | ✓ | ✓ | Yes: clipboard history window |
| 21 | GOV.UK Design System | /components/summary-list/ | ✓ | ✓ | Yes: the summary-list component |
| 22 | SaaSFrame (gallery) | saasframe.io | ✓ | — | Yes: screen-type gallery (landing, dashboard, empty state, modal) |

**Not done, and why.** Mobbin needs an account; I did not sign up. Dribbble returned an empty document to the automated browser. Godly redirected to recent.design and was not studied. Pinterest and the Lovable templates were not visited. With ServiceNow blocked, Samsara partial and Airwallex's desktop page blank, 19 of the 22 rows yielded usable product or layout observations. That clears the 20-interface bar only if the GOV.UK and SaaSFrame rows are counted. I'm stating this plainly instead of rounding it up.

## Observations by topic

### 1. Hero composition: the product is in the first screen

- **Intercom helpdesk** puts a three-pane product (inbox list, conversation, Copilot panel with a "Draft reply" and a **Send to Ravi** button) across the full width at y≈230, against a bold abstract shape. The UI text is about 9 px, but the *shape* of the product reads instantly. A headline and a short paragraph sit above it in two columns.
- **Flexport** overlaps the product (an overview screen with "There are 3 overdue tasks and 1 due today" in red, shipment counts, and a map) onto the bottom edge of a photographic hero. The copy above is centred and short: three lines of headline and three lines of body.
- **Linear** shows a single issue screen, dark on dark, below a two-line headline. The screenshot is cropped so the issue title "Trip summary" is set large.
- **Front** frames its inbox in a tinted panel and pulls **one floating card** ("Assigned to Operations Agent · Reviewed Expedite order policy") out in front of a deliberately blurred product.
- **Zendesk** uses a photo, but layers two **real chat bubbles** ("I found the issue and applied your reward points", with ✓ "Verified reward balance and identified checkout issue") over it.

**Takeaway for OpsDesk.** Blur or crop the full workspace and pull one or two *legible* floating panels forward: the consent card (₹ amounts, Approve) and the SLA chip. This is the Front and Zendesk move applied to real OpsDesk UI. Our current hero puts a full-width screenshot at about 70 % scale below a 60-word paragraph. It has the Intercom structure without the boldness, and nothing in it is legible.

### 2. Headline width and copy length

- Hero headlines across the set are 2–4 lines, and the supporting text is **one or two sentences**. Ramp: "Time is money. Save both." with one line. Brex: one sentence. Flexport: three short lines.
- Ours is a strong headline followed by a 60-word paragraph that wraps to four lines on desktop and nine on a phone.

**Takeaway.** Cut the description to about 25 words. Move the long explanation into the sections below.

### 3. Product data presentation (Mercury demo, Ramp, Front)

Measured on the **Mercury demo** transactions page at 1440:

- Body and table text is about **16 px** (estimated from the capture, not measured in the DOM). Row height is about **50 px**. Column headers are 13–14 px muted, sentence case. There is no all-caps.
- Amounts are right-aligned, set in tabular figures, with **cents in a smaller size** ("−$750.00", with the .00 raised and smaller). Positive amounts are green and negative are ink.
- A **summary strip** (Net change, Money in, Money out) sits between the filter bar and the table. It is not a row of cards: three label-over-value pairs with no borders.
- **Filters are quiet chips** with chevrons (Saved views, Filters, Date, Keyword, Amount). The secondary actions on the right are icon-only.
- Each counterparty has an avatar in front of its name. Status ("Failed") is a small outlined chip only where it matters; every other row has none.
- The sidebar is light, 220 px, at 16 px, with a count on "Tasks 11" and a "New" tag on Command.

**Ramp** product crops (Payments, Vendor renewals, Forecast) use the same idea: a white panel, 12–13 px muted headers, status as a small tinted chip, and amounts right-aligned. **Front** shows an approval card ("Update knowledge base article") with **Approve / Discard / Edit manually** as three equal-weight text buttons and a small "Needs info / check first" chip.

**Takeaway.** Use a 14 px app body with 16 px for reading text, and 48 px rows. Use a summary strip instead of KPI cards where the numbers are context, not destinations. Show status chips only where the state is exceptional; a column of "Open Open Open" is noise. Right-align amounts in tabular figures.

### 4. Navigation geometry

- **Mercury**: a light sidebar of 220 px, items at 16 px with 36 px rows, a product switcher (Banking / Payroll / Books) as a segmented control at the top, and bookmarks below a divider.
- **Linear** (in-product shot): a narrow dark sidebar with grouped sections (Favorites, Workspace, Your teams) and small 13 px items, plus a breadcrumb and tab chips (Overview / Activity / Signals / Issues) in the content header.
- **Stripe docs**: a top product bar, a left tree with ALL-CAPS group labels, and a right "on this page" rail.

**Takeaway.** Our navy sidebar is in line with Linear and is a sound choice. Add counts to queue items as Mercury does with "Tasks 11", and raise the item size to 14 px. Don't move to a light sidebar: the navy is part of the identity (see 03).

### 5. Conversational and agent UX (Intercom, Front, Vercel, Zendesk)

- **Intercom Copilot**: a right-hand panel headed by "What happened", a short paragraph with an inline link chip (**Linear LIN-2214**), then a **Draft reply** block and an explicit **Send to Ravi** button. Sources show as a small "2 sources" chip under the draft.
- **Intercom Fin, "Fin and your team"**: a yellow **Summary** callout with three bullets inside the conversation. It is the only tinted element in the thread.
- **Front**: agent approvals as cards with Approve / Discard / Edit manually. An assign menu lists AI agents beside people.
- **Vercel**: an AI chat panel with three suggested actions as icon-led rows (Translate this page, Analyze for insights, Create a task tracker).

**Takeaway for the assistant.**
- One "what happened" summary per issue.
- Sources collapsed to a count ("3 sources") that expands to the list.
- One tinted callout per screen, used for the thing needing a decision: the consent card.
- Decision buttons with plain verbs.

None of these products show tool names (`nlu.parse`) to the end user.

### 6. Forms and summary lists (GOV.UK, Atlassian)

- **GOV.UK summary list**: key in bold on the left, value in the middle, and a "Change" link on the right of each row, separated by hairlines. There is no card per row.
- **Atlassian JSM**: a work-email field, a full-width primary button, then an "Or continue with" divider and four equal SSO buttons. Two options, clearly separated.

**Takeaway.**
- **Ticket details** become a summary list with an inline Change link per editable row, replacing the 11 px "Change type" link.
- **Sign in** uses the Atlassian two-option structure, but with "Try the demo" as the primary option.

### 7. Mobile behaviour

- **Mercury transactions at 390 px** keeps the table (date and counterparty visible) and lets the remaining columns and the filter chips run off the right edge of their own area, not the page. I only captured a still, so I did not test how that area scrolls.
- **Brex, Ramp, Zendesk and Airwallex on phones**: hero copy, then an email field and a full-width CTA, all above y≈400. The product image comes after.
- **Front and Flexport on phones**: the product preview is shown at a crop, not scaled down whole.
- **Linear on phones**: the product shot is cropped to its left half (sidebar plus title), so the text stays readable.

**Takeaway.**
- The homepage phone hero uses a **cropped** product region (the consent card alone), not the whole workspace at 25 %.
- Tables keep card stacking (already built), but toolbars become a horizontally scrolling chip row.

### 8. Visual depth and surfaces

- Ramp, Mercury, Intercom and Stripe use **one** surface colour for content (white). Separation comes from spacing and hairlines, with a single soft shadow reserved for floating things (menus, the "Try out Mercury" popover, Front's floating card).
- Retool's gallery and Datadog's collage are the only places with heavy shadow, and both are marketing pieces, not product.

**Takeaway.** Use at most one bordered container per region. Use shadow only for overlays (menus, dialogs, popovers, floating marketing panels).

### 9. Typography

- Product UIs: Mercury sets its app in a sans at about 16 px; Linear and Front use Inter-like grotesques at 13–14 px; Stripe docs use 16 px reading text.
- Marketing: three of the set use a serif display (Linear Method, Intercom Fin, Intercom helpdesk's light grotesque). Two use condensed uppercase display (Samsara, Wise). That is mostly brand theatre; for an ops product it adds personality without clarity.

**Takeaway.** Keep Inter Variable; the research gives no compelling reason to change it. Get personality from scale contrast (a 56 px headline against 16 px body), not a second display face. Use tabular figures for every number.

## How this becomes the OpsDesk direction

We are **not** copying any one of these. The direction in [03](03_SECOND_PASS_DESIGN_SYSTEM.md) takes:

| From | We take | We reject |
|---|---|---|
| Linear | Navy-dark structure, grouped sidebar, tabs as quiet chips | All-dark product (too much dark for an all-day ops tool) |
| Flexport | Exceptions stated as a sentence with red numbers ("3 overdue tasks"); product overlapping the hero edge | Photographic hero |
| Ramp / Mercury | Summary strip, quiet filter chips, tabular money with small cents, 48–50 px rows | Neon accent colour |
| Intercom / Front | "What happened" summaries, sources as an expandable count, one floating decision card | Purple and blue gradients |
| GOV.UK | Summary list with an inline Change link | GOV.UK's visual identity |
| Atlassian | Two clearly separated sign-in options | — |

**The OpsDesk-specific idea is the deadline board.** Airline departure boards are travel's own way of showing time pressure. OpsDesk uses that idea, restrained, for the one thing ops staff scan all day: time left. SLA countdowns are set in tabular figures in a fixed-width cell, past-due rows get a solid danger marker, and the overview opens with a proportional deadline strip. It is the one bold element. Everything around it stays quiet.
