# 02 — Design research synthesis

What the 100 sites in `01_100_WEBSITE_RESEARCH.md` have in common, and what OpsDesk takes from them.

## How to read the counts

"Rows" means how many of the 100 research rows mention the pattern. Each row records only the few things that stood out on that site, so these counts are **lower bounds**, not a census: a site can use a skip link without its row saying so. The text reader could not see layout, colour or motion. To cover that gap, four references were opened in a real browser on 22 Dec 2026: Linear (phone width), GOV.UK Design System error summary (phone width), Flexport (1440 px) and Stripe Radar (1440 px). What was seen there is marked **(seen)**.

## 1. Marketing homepage structure

- **How common:** nearly universal among B2B and operations sites. The order is headline → product proof → capabilities → how it works → trust → closing call to action.
- **References:** Linear #1, Flexport #41, Uber Freight #49, Datadog #16, Render #19, Hinge Health G-2, Netflix #87.
- **Why it works:** the visitor learns *what it is* in one line, then sees it, then learns how it behaves, then decides.
- **Use in OpsDesk:** the public homepage at `/` follows this order: hero with the real ticket workspace, three portals, capabilities, a seven-step "how it works", safeguards, and "try the demo".
- **Don't use:** stat bands and logo walls (35 rows mention stats, ROI or "#1" claims, and almost all of those rows list them under *Avoid*). OpsDesk has no customers and no measured outcomes, so it shows none.

## 2. Navigation and information architecture

- **How common:** at least 5 rows describe navigation grouped by job (Shopify #51, Vimeo I-7, Cloudflare #15, Datadog #16), and 15 rows split visitors by role or audience (Navan 33R, Brilliant #77, Teladoc #68, Coursera #71).
- **Why it works:** people arrive with a job ("work my queue", "approve this"), not an org chart.
- **Use in OpsDesk:** the app sidebar is grouped by job (Queues / Bookings and decisions / Reporting). Each role sees only its own screens. The sign-in page groups demo users by where they work.
- **Don't use:** mega-menus. OpsDesk has at most 11 destinations per role, so a flat grouped list is enough.

## 3. Hero and product-preview patterns

- **How common:** 5 rows explicitly call out real product UI in the hero or capability cards. **(seen)** Linear keeps its product screen in the hero even at phone width. Flexport overlaps a live dashboard ("Shipments 766", "3 overdue tasks and 1 due today") onto the bottom of the hero.
- **References:** Flexport #41, Uber Freight #49, Datadog #16, Oura G-1, Codecademy 73R, Code for America #100.
- **Why it works:** a real screen proves the product exists, and a stock photo proves nothing.
- **Use in OpsDesk:** the hero shows a real screenshot of the ticket workspace, labelled "Synthetic demo data". The showcase uses four more real screens.
- **Don't use:** photography (Flexport's ship photo), abstract 3D art, or invented mock-ups.

## 4. Content and section sequencing

- **How common:** 18 rows mention numbered steps or a stepped explainer (Vercel #11, GitLab #14, Render #19, Kuehne+Nagel #50, Hinge Health G-2, IKEA #57).
- **Why it works:** a real sequence is easier to follow when it is numbered.
- **Use in OpsDesk:** the seven-step "From a booking problem to a verified fix" is numbered because it *is* a sequence (raise → triage → investigate → quote → consent → execute once → verify).
- **Don't use:** numbering for things that are not steps. The capability groups and safeguards are unnumbered.

## 5. Enterprise dashboard structure

- **How common:** 8 rows show severity- or urgency-ranked lists, and 7 rows show deadline cues (Samsara 43R, Flexport #41, Pluralsight 75R, Walmart #60, Netflix #87).
- **Why it works:** a lead's first question is "what needs a human now?", not "what are the totals?".
- **Use in OpsDesk:** Overview opens with a one-line situation ("1 past due and 1 at risk. 2 tickets wait in triage."), then the five deadline tiles, then "Needs attention now", the five tickets closest to their deadline.
- **Don't use:** a 20-widget wall (Flexport's control tower lists it as *Avoid*), or charts with no decision attached.

## 6. Sidebar and top navigation patterns

- **How common:** a persistent left sidebar plus a slim top bar is the norm for every operations product in the set (Linear, Flexport control tower, Samsara, PagerDuty, Cloudbeds). **(seen)** Stripe Radar puts a product sub-nav in the top bar under the global nav.
- **Why it works:** the sidebar says *where you can go*, and the top bar says *where you are and who you are*.
- **Use in OpsDesk:** a navy sidebar (collapsible to icons, choice remembered) holds the grouped screens. The top bar holds a breadcrumb, presence, notifications, the user and sign out. Below 1024 px the sidebar becomes a drawer.
- **Don't use:** a second horizontal tab bar of sections. One navigation system per screen.

## 7. Tables, filters, sorting and search

- **How common:** 8 rows mention chips used as filters (MIT OCW #80, Vimeo I-7, Substack 90R), and several mention dense ranked rows (Hacker News I-2, edX #72).
- **Why it works:** an operator scans the same columns down a list, and a uniform metadata line makes rows comparable.
- **Use in OpsDesk:** queue tables keep fixed columns (time left first). On phones each row becomes a card with labelled values instead of a sideways-scrolling table.
- **Don't use:** infinite scroll for queues (Substack 90R, *Avoid*). OpsDesk uses an explicit "Show more".

## 8. Forms and multi-step workflows

- **How common:** 7 rows mention inline errors or validation (Maersk #42, Motive 44R, Kaiser 63R, GOV.UK #91, GC Design System 96R). Step-progress text appears in IKEA #57, Freightos 45R and Hinge Health G-2.
- **Why it works:** an error next to the field it is about, in plain words, tells the person what to do.
- **Use in OpsDesk:** sign-in shows "Enter your email address." / "Enter your password." next to each field and marks it `aria-invalid`. The password can be shown. The server's own error message is shown as an alert.
- **Don't use:** browser-native validation bubbles (inconsistent, not styled), or error text that blames the user.

## 9. Tabs, breadcrumbs and secondary navigation

- **How common:** 10 rows mention tabs (Teladoc #68, Coursera #71, Scrimba 79R with counts, Front #9). Breadcrumbs: Airbnb #31. **(seen)** GOV.UK has breadcrumbs on every component page.
- **Why it works:** tabs switch views of *one* object, and breadcrumbs show where a detail page sits.
- **Use in OpsDesk:** the ticket workspace uses tabs for Conversation / History / Agent trace (views of one ticket). Every app page shows a breadcrumb (section / page) in the top bar.
- **Don't use:** tabs as site navigation.

## 10. Data visualisation

- **How common:** rare on homepages, and when present it is tied to a decision (Stripe Radar's labelled risk score #21, Flexport's exceptions by urgency #41, Ramp's "spent / limit" #23).
- **Use in OpsDesk:** numbers are shown as labelled tiles that link to the tickets behind them (Past due → At risk queue). Evaluation figures always say how they were produced ("From 12 test scenarios with scripted answers, not live tickets").
- **Don't use:** decorative charts or sparklines with no action.

## 11. Empty, loading, success and failure states

- **How common:** 6 rows (Service NSW #95 "Reload the footer", India.gov.in #93 maintenance notice, DigiLocker #94 "possible reasons → steps", Educative 76R run-state text, Cloudbeds 38R loading message).
- **Why it works:** a state that names what happened and what to do next keeps the person moving.
- **Use in OpsDesk:** every list has a skeleton, an empty state that says how items arrive ("A ticket shows here when its time starts to run out."), and a per-section load error with Retry.
- **Don't use:** blank screens or spinners with no text.

## 12. Mobile and responsive patterns

- **How common:** visible in markup on a few sites (separate mobile assets, the mobile mega-menu with Back on UNICEF #99, Open/Close menu labels on IKEA #57). **(seen)** Linear and GOV.UK at phone width collapse navigation to one "Menu" control and keep content full-width.
- **Use in OpsDesk:** below 1024 px the sidebar is a drawer behind "Open menu". Tables become cards below 768 px. Checked with no sideways scroll on every ops screen at 360 and 390 px.
- **Don't use:** separate mobile and desktop markup (Hinge Health G-2, *Avoid*).

## 13. Accessibility

- **How common:** 9 rows note skip links, 5 note pause controls on motion, and 5 note equal-weight Accept/Reject cookie buttons. **(seen)** GOV.UK and Stripe both give Reject the same size as Accept.
- **Use in OpsDesk:** a "Skip to content" link, landmarks (`banner`, `navigation "Main"`, `main`), a visible 2 px focus ring everywhere (a lighter ring on navy), `aria-current` on the active page, `prefers-reduced-motion` respected, and labelled icon buttons.
- **Don't use:** colour alone for status. SLA chips carry text ("At risk, 25m left").

## 14. Motion and micro-interactions

- **How common:** carousels and rotating headlines appear in 8 rows, and are listed under *Avoid* in most of them.
- **Use in OpsDesk:** motion only answers an action: the drawer opening, a spinner on the button being pressed.
- **Don't use:** auto-rotating content, entrance animations on scroll.

## 15. Visual design systems

- **How common:** design-system sites in the set (GOV.UK #91, USWDS 18R, GC Design System 96R) all publish tokens, components and patterns separately, and all lead with error summary, step indicator and plain-language rules.
- **Use in OpsDesk:** tokens in `web/src/app/index.css`, components in `web/src/design`, rules in `03_DESIGN_SYSTEM.md`.

## The design direction for OpsDesk

**A calm operations desk, deep navy for structure and white for work.**

- **Structure in navy, work on white.** The sidebar, the public hero and the safeguards band are navy. Everything a person reads or edits sits on white or a near-white canvas. Teal is the single action colour.
- **Decision first.** Every screen opens with what needs a human now: the situation line, time left, the pending approval.
- **Proof, not claims.** Real screens labelled as synthetic data, figures that say how they were measured, and no logos, testimonials or invented statistics.
- **Evidence beside action.** Findings carry their source, quotes carry their terms, and consent is bound to one quote. The interface shows this chain rather than describing it.
- **Plain words.** Sentence case, verbs on buttons, errors that say what to do.
