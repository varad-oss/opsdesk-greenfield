# 01 — 100-website design research

Inspected 22 December 2026 for the OpsDesk frontend redesign.

## Method, and what it can and cannot show

- **How:** an automated page reader fetched each official homepage, and for most sites one product or detail page as well. Ten readers ran in parallel, one per category. Each reader recorded only what the fetched page contained.
- **Limits:** the reader returns page text and markup, not pixels. Whitespace, grid, colour, type scale, responsive behaviour and animation were therefore **not observable** for almost every site. Where a row mentions them, the evidence was in the markup itself: separate mobile image assets, pause controls, `details/summary` elements. Visual qualities were checked separately in a browser for a small set of key references (see `02_DESIGN_RESEARCH_SYNTHESIS.md`).
- **Blocked sites:** many sites refuse automated readers (HTTP 403, bot challenges, empty shells, timeouts). Each was **replaced** with a comparable site in the same category and logged in the table below. No blocked site was described from memory.
- **Partial pages:** some long pages were cut off. Those rows say "partly from a summary" where the second half came from a model-extracted summary rather than verbatim text.
- **Count:** 100 successful inspections, 10 in each category. 54 attempts failed and are listed under "Blocked and replaced".

The columns are kept short on purpose. "Pattern seen" is the observed structure; "Use in OpsDesk" is the idea we took; "Avoid" is what we decided not to copy.

## A. B2B SaaS, collaboration and productivity

| # | Site | Pages read | Pattern seen | Use in OpsDesk | Avoid |
|---|---|---|---|---|---|
| 1 | Linear | home, /workbench | Plain headline. A four-step Intake → Plan → Build → Review sequence. Agent sessions are filed under their project, and "sessions waiting on a review or a decision stand out". | Put cases that need a human decision at the top. File every agent run under its case. Show evidence beside the proposed action. | IDE/PR framing, Beta badges |
| 2 | Notion | home, /product/features | "A shared brain for your team and agents." Department tabs. Features page names agent permissions, agent run history, suggested edits and version history. | Make agent permissions and run history first-class. The agent proposes and a person approves, without overwriting anything. | 326-item feature index |
| 3 | Slack | home, /features/slackbot | Rotating action chips with pause/play. "Every agentic action gets a full audit trail and human-in-the-loop approval." | State the approval and audit promise plainly. Show approval status inline in the thread. | Unsourced ROI stats |
| 4 | Asana | home, /product/service-management | "One front door for requests and cases." SLA timers per request type. "Every agent has an identity, scoped permissions, an audit trail, and cost constraints." | An agent-governance panel. SLA timers by case type. | "85% of Fortune 100" claims, mascot cards |
| 5 | monday.com | home, /w/service (home partly from summary) | Escalation "with full context". Teams decide what the AI handles alone and what needs review. | On handoff, show history plus next steps. A per-case-type autonomy setting. | Animated avatars with fake counters |
| 6 | Atlassian | home, /collections/service | Collection cards list connected apps as chips. One number per customer story. | Connected-system chips on capability cards. | Abstract hero line |
| 7 | Zendesk | home, AI agents page | Test agents against scenarios before go-live. QA on every outcome. ROI calculator. | Replay and evaluation evidence as a trust signal (OpsDesk already has evals). | Platform-wide vanity stats |
| 8 | Intercom | home, /helpdesk/tickets | Screenshot caption: "Fin asking a teammate to approve a refund reply". Customer, back-office and tracker tickets. Ticket states. | Make approval-before-send a visible step. Use a tracker case for one disruption that touches many bookings. | Superlatives, review badges |
| 9 | Front | home, Autopilot page | "Customer work isn't a single-player game." Five tabs. "You define when Autopilot acts… and when to safely escalate." Travel listed as an industry. | An "acts within your rules" block. A step-by-step trace for every agent run. Team tiles as role entry points. | "591% ROI" claims, comparison SEO nav |
| 10 | HubSpot | home, AI customer agent page (home partly from summary) | Pausable carousels. "Test before you go live… step in whenever you need to." A High Contrast toggle in the header. | Keep agent work inside the case thread. | Seven-hub product grid, pop-ups |

## B. Developer tools, cloud platforms and AI products

| # | Site | Pages read | Pattern seen | Use in OpsDesk | Avoid |
|---|---|---|---|---|---|
| 11 | Vercel | home, /docs/agent.md | Three-step explainer. The agent is read-only by default, and a scoped plan is approved before any change. | Investigation is read-only. A write needs an approved, scoped plan. | Terminal install block |
| 12 | Supabase | home, /database.md | "Build in a weekend. Scale to millions." A "What do you want to do?" table maps goals to destinations. | A goal-to-destination map for new users. Row-level access shown as a named feature. | CLI/MCP setup copy |
| 13 | GitHub | home, /features/copilot | Hero with an email field. Cards: image, title, one line, two links. Sessions start from an issue. Usage alerts at 75/90/100%. | Agent sessions start from the case. Alert thresholds before an SLA breach. | Live public activity feed, logo wall |
| 14 | GitLab | home, Duo Agent Platform | Numbered "One control plane" steps. Activity log beside a session list. Human checkpoint "where your policy calls for one". | An agent activity log with status. One traceable approval trail. | Cube illustrations |
| 15 | Cloudflare | home, /products/workers | Products grouped into five categories. A numbered getting-started list. | Group capabilities into a few plain categories. | List-heavy directory |
| 16 | Datadog | home (partly from summary) | Product cards with real dashboard screenshots and a one-line tagline each. Analyst banners above the hero. | Capability cards with real screenshots. | Mega-menu, analyst banner stack |
| 17R | Retool (replaces PostHog) | home, /govern-enterprise-apps | Governance is inherited by every app: RBAC, audit logs, SSO. Admin view: "what's running, who has access… what changed". | An admin view of what the agent did and who approved it. | "Vibe-coded" framing |
| 18R | U.S. Web Design System (replaces Sentry) | home | Four cards (Components, Patterns, Tokens, Utilities). A "Here's how you know" trust explainer. Step indicator and process list components. | A step indicator for multi-step booking changes. A plain "why this is safe" explainer. | Federal banner and footer |
| 19 | Render | home | "Click, click, done." in three steps. A security block with bold labels: audit logging, RBAC. | A scannable security block with bold labels. | "8 million developers" claim |
| 20 | Replit | home, /products/agent | Prompt box with example chips. The agent tests in a browser and reports back. Cookie banner with Reject. | Show the agent's self-check as a report you can review. | "Self-Driving Company" framing |

## C. Fintech, banking and payments

| # | Site | Pages read | Pattern seen | Use in OpsDesk | Avoid |
|---|---|---|---|---|---|
| 21 | Stripe | home (/in), /radar | Risk verdict shown as a labelled score with the signals behind it. Reviews tab separate from Rules. | Show findings as a verdict plus the evidence behind it. Keep a review queue separate from the rules. | Staged scanning animation, uptime claims |
| 22 | Wise | home (/in), /send-money | Calculator: "You send exactly / Recipient gets / Arrives / Total fees included". Routes compared side by side. | The quote preview shows the total, the fee and the timing. Say what happens after confirmation. | Fee claims, review collage |
| 23 | Ramp | home, /corporate-cards | "spent / limit" on every card. Questionable vendors are flagged for approval, not blocked. Approvals routed by amount and role. | Approval routing by threshold and role, stated in plain words. | Tagline, savings %, testimonial wall |
| 24 | Mercury | home, /business-banking | Approval rules and permissions sold as a headline benefit. Pricing lists exact exceptions. | Make "controls at your fingertips" a homepage theme. | Yield claims |
| 25 | Brex | home | "Control spend before it happens." Metrics carry a methodology note with a date. | Frame controls as "before money moves". Date every figure. | Unsourced metrics, file-name alt text |
| 26R | Airwallex (replaces Revolut) | home, Spend AI page | Approvers "focus only on what truly needs review". Each flag cites its policy. | An exception-first queue. Every agent flag cites its rule. | "10x" headline |
| 27 | Monzo | home (partial), /current-account | Extra verification for large payments. "This feature tells you if you're really speaking to Monzo." Equal Reject/Accept buttons. | Extra confirmation for high-value actions. | Brand coral, award badges |
| 28 | Plaid | home, /products/auth | "You're in control of who has access", plus a page to manage connections. | A plain consent promise, and a place to see what was permitted. | Conversion claims |
| 29 | Robinhood | home, /crypto/wallet | The risk sentence sits in the same card as the feature. | Put the risk and limit line next to the action, not in a footer. | Crypto promos |
| 30 | Chime | home (partly from summary) | "Chime is a fintech, not a bank" sits beside the CTA. Numbered disclosures. | Put the synthetic-data disclaimer next to the demo entry. | "#1" claims |

## D. Travel, hospitality and booking

| # | Site | Pages read | Pattern seen | Use in OpsDesk | Avoid |
|---|---|---|---|---|---|
| 31 | Airbnb | home, one listing | Booking summary "2 nights in Manali" with explicit dates and guests. Source label: "provided by the Host and reviewed by Airbnb". Host response rate shown next to the contact action. Skip link, breadcrumbs. | A one-line booking summary. Label where each fact came from (agency, supplier, system). Show supplier response time next to "message supplier". | Search-first consumer hero, gamified badges |
| 33R | Navan (replaces Expedia) | home, /product/navan-edge | Role chooser under the H1. FAQ: "will always ask for your explicit confirmation before booking, changing, or canceling". | Consent stated in product copy. Role-based entry cards. | Flip cards, logo wall |
| 34R | Perk (replaces Skyscanner; partly from summary) | home, /platform/travel | Approval card carries "trip, policy, cost, and reason". Disruption alerts. Stats with method footnotes. | Approval card template: booking, policy, cost, reason. | Unsourced "hours saved" figures |
| 35R | Amadeus (replaces Google Travel) | home, /cytric/overview | Industry tiles. Capability cards with a one-line outcome. | Capability cards with one outcome line. | Eight-audience homepage |
| 36R | Sabre (replaces Tripadvisor; partly from summary) | home, /agency-mosaic | "One record for every team." "Book and service every trip on one screen." Some menu links were dead `#` placeholders. | One case shared by agency, supplier and ops. Never ship dead links. | Placeholder links, brand jargon |
| 37R | Mews (replaces Marriott) | home, /property-management-system | "Smart detail window with all key guest info in one place." A sticky anchor bar. "Dashboards refresh every two hours." | A detail side panel beside lists. State the data's freshness. | Award walls, unsourced ROI |
| 38R | Cloudbeds (replaces Hilton) | home, /property-management-system | One command centre with smart filters. Tickets and tasks in one inbox. Demo form with required markers and a loading message. | A unified queue. Role-based permissions in plain words. Honest loading copy. | "Not your average PMS" |
| 40 | Hopper | home (/trips was empty) | Segmented control for trip type. Optional toggle reveals extra fields. Alerts kept separate from search. | Segmented controls for case type. Progressive disclosure in forms. | Deal-hunting upsells |
| D-1 | Trip.com (replaces TBO, blocked) | home | "Find bookings" lookup near the top. Support promise: "approx. 30s". | Booking lookup in the top bar. A response-time promise shown as an SLA. | Ad-banner stack |
| D-2 | Kayak (replaces SiteMinder, blocked; partly from summary) | home | Search module with mode toggles. "Trips" with status alerts. | "Watch this booking" alerts. | 60-entry currency menu |

## E. Logistics, operations and supply chain

| # | Site | Pages read | Pattern seen | Use in OpsDesk | Avoid |
|---|---|---|---|---|---|
| 41 | Flexport | home (partly from summary), /technology/control-tower | Live product preview in the hero: "Shipments 766, 4 with exception(s)". Exceptions chart by category with Low/Medium/High urgency. Dated legs pairing estimated and actual. "3 overdue tasks and 1 due today". | Exceptions by category and urgency. A timeline pairing estimated and actual dates. A one-line triage summary above the queue. Real product UI in the hero. | 20-widget single screen |
| 42 | Maersk | home | Dismissible disruption banner linking to an update page. One tracking field that accepts several ID types, with inline validation. | A disruption banner linked to affected bookings. One reference search for any ID type. | Multi-carousel marketing |
| 46 | Shippo | home | Segment cards, each with one CTA. Stat band. | Role entry cards. | Discount-led hero |
| 49 | Uber Freight | home (partial), /technology/tms | Control-tower visual beside the H1. Benefits phrased as named outcomes. Lifecycle tabs. In-page anchor nav. | Product visual beside the headline. Lifecycle tabs: raise → triage → resolve → verify. | Scale claims |
| 50 | Kuehne+Nagel | home, /digital-services/mykn | Quote/track panel with mode tabs. "Proactive alerts for key milestones." Quote → Book → Track → Explore → Reporting strip. | Short-verb lifecycle strip. Milestone alerts tied to SLA checkpoints. | Corporate stat wall |
| 43R | Samsara (replaces DHL) | home, /incident-center | "Never let a critical incident go unresolved." Severity-ranked incident list. One investigation view. Per-role views over one feed. | A severity-ranked triage queue. Role-filtered views of one disruption feed. | Automated physical actions with no approval |
| 44R | Motive (replaces FedEx) | home, /operations-intelligence | Events classed by severity with attached visual proof. Explicit form validation. | Every event card carries severity plus evidence. | Region interstitial |
| 45R | Freightos (replaces UPS) | home, /enterprise | "Traditional vs Digital" table. Flags rate submissions outside the rules. Disruption alert feed. Step 1 of 3 form. | Rule-based sanity checks before human review. | Lead modal for everyone |
| 47R | PagerDuty (replaces project44) | home, /platform | "You decide whether Paige runs the fix end-to-end or waits for your sign-off." Incident console: triggered, acknowledged, resolved. | A human-in-the-loop choice. AI proposals kept visually separate from pre-approved automation. | Named mascot agent |
| 48R | incident.io (replaces FourKites) | home, /investigations | Hypothesis cards with sources, blast radius and next step. An investigation timeline. A boundary statement for what the agent is allowed to change. | Finding card: what, why, confidence, evidence, affected scope, next step. State the agent's limits. | Marketing mock-ups |

## F. Ecommerce and retail

| # | Site | Pages read | Pattern seen | Use in OpsDesk | Avoid |
|---|---|---|---|---|---|
| 51 | Shopify | home | Mega-menu grouped by job. Module tabs. Three-step onboarding. Skip link. | Navigation grouped by job, not by org chart. | Rotating headline |
| 56 | Apple | home | Repeated tile: headline, one claim, Learn more plus Buy. Footer grouped by audience. Descriptive alt text. | Consistent tile anatomy. Footer groups by role. | Full-bleed product photography |
| 57 | IKEA (global) | home | "Question 1 of 8" progress text. Skip-carousel control. Menu toggles labelled Open/Close. | Explicit step-progress text. | Editorial quiz content |
| 60 | Walmart | home | Header shortcuts: Reorder, Lists. Deadline tiles: "Order by 4pm, 12/24". Skip link. | "My queue" shortcuts. Deadline-led cues. | Price urgency |
| 52R | Allbirds (replaces Amazon) | home | Persistent top strip for one threshold. Policy overlays. Quick add. | A single-line alert strip. Short linked policy overlays. | Discount urgency |
| 54R | Target (replaces Etsy; partly from summary) | home | Skip to main and skip to footer. Rotating banner with pause. Sponsored labels. | Skip links. Pause on any motion. | Sponsored density |
| 58R | Everlane (replaces Patagonia) | home | "$75.00 away from free shipping" progress line. Women/Men persona toggle. | "X left before threshold" lines. A persona toggle. | Duplicated footer |
| 59R | Flipkart (replaces Sephora; partly from summary) | home | Account menu groups Orders, Notifications, Support. Header delivery-location selector. | Group the account menu. A context selector in the header. | 14-item discount strip |
| F-1 | Glossier (replaces eBay) | home | Status badges on cards. "Notify me" for unavailable items. Pause control on the slideshow. | Status chips. "Notify me when the supplier replies". | Sale framing |
| F-2 | Casper (replaces Nike; partly from summary) | home | Trust facts row (trial, warranty, reviews). Phone link in the utility bar. | A visible way to reach a human. | Promo crowding |

## G. Healthcare and wellbeing

| # | Site | Pages read | Pattern seen | Use in OpsDesk | Avoid |
|---|---|---|---|---|---|
| 61 | One Medical | home | Price and scope stated in one line. App features listed one verb per line. External links say "Opens in a new window". | A "what you can do" list with one verb per line. | Promo banners |
| 65 | Cleveland Clinic | home | "Not sure where to go for care?" routing card. "Need help?" block. Pause control on the hero video. | A "Not sure where to start?" routing card on the homepage. | Nine-column services grid |
| 66 | NHS | home | Skip link first. Plain next-step box: "For a life-threatening emergency call 999." Report-an-issue link and accessibility statement. | Plain "what to do next" copy. A report-a-problem link. | Text-only sparseness for an app |
| 68 | Teladoc | home | Audience tabs. Two hero actions side by side. Language switch. | Role tabs on the public site. | Celebrity partnership |
| 69 | Headspace | home | "What kind of headspace are you looking for?" intent picker. FAQ covers cancellation. | An intent picker: "What do you need to do?" | Urgency pricing copy |
| 62R | Practo (replaces Oscar) | home | Intent-first service cards with a speed claim. Card links had no accessible names. | Problem-to-action cards, each with an accessible name. | Repeated testimonials, 2017 copyright |
| 63R | Kaiser Permanente (replaces kp.org redirect) | home | "Today's suggestions" chips. An "Important notices" block. Urgency tiers: Emergency, Urgent, After hours. ZIP error text. | Urgency tiers for SLA. A notices block for disruptions. | Consumer mega-menu |
| G-1 | Oura (replaces Mayo Clinic) | home | Headline stat footnoted with sample size. Real app screens shown as a collage. | Footnote every claim, or don't make it. | Wellness claims |
| G-2 | Hinge Health (replaces Zocdoc; partly from summary) | home | One primary CTA repeated in header, hero and close. "Step 1 of 4" explainer. | One primary CTA, repeated consistently. | Duplicated desktop/mobile markup |
| G-3 | BetterHelp (replaces Calm) | home | Large choice cards answering "what type?". Session-expiry modal with "Keep me active". | A role picker on the demo entry. A session-expiry warning. | Emotionally heavy copy |

## H. Education and learning

| # | Site | Pages read | Pattern seen | Use in OpsDesk | Avoid |
|---|---|---|---|---|---|
| 71 | Coursera | home | Audience tabs. "What brings you to Coursera today?" Stat with a footnoted source. | A goal-based entry question. | Sale carousels, link-sprawl footer |
| 72 | edX | home | The same metadata line on every card (type, duration, level). Skip link. | A uniform metadata line on queue rows. | Vanity stat band |
| 77 | Brilliant | home | "I'm a learner / I'm a parent or teacher" split. Topic tree with counts. | Audience split at the entry point. | Repeated blocks |
| 80 | MIT OpenCourseWare | home (first 40k chars; rest partly from summary) | Structured IDs and level tags. Every chip works as a filter. "New to OCW? Get started". | Booking refs as first-class IDs. Chips that filter. | Donation banners above the fold |
| 73R | Codecademy (replaces Khan Academy) | home | Pause-animation control. Labelled three-panel screenshot. | Annotated product screenshots on the homepage. | Logos, testimonials |
| 74R | DataCamp (replaces Duolingo) | home | Persona cards. Collapsible `details` lists. Level, duration and count labels. | Native disclosure elements. | Learner-count claims |
| 75R | Pluralsight (replaces MasterClass) | home | "See readiness and risk early." Carousel with a "1 of 3" counter. | "Where is the risk now" framing for ops leads. | Analyst claims |
| 76R | Educative (replaces Udemy) | home | Explicit run-state text: "Running 6 test cases…" then "All 6 passed". "No credit card needed". | Explicit run-state text for long agent steps. | Slogan |
| 78R | Exercism (replaces Skillshare) | home | Language names shown native plus English. "Coming soon" labels. Accessibility statement. | Honest "coming soon" labels instead of dead links. | Count-based headline |
| 79R | Scrimba (replaces FutureLearn) | home | Discover / Started / Completed tabs with counts. "Takes 2 min – no signup". Equal Allow/Deny cookie buttons. | Queue tabs with counts. A time-to-start promise on the demo entry. | Discount CTA in nav |

## I. Media, publishing and entertainment

| # | Site | Pages read | Pattern seen | Use in OpsDesk | Avoid |
|---|---|---|---|---|---|
| 87 | Netflix (India locale) | home | One primary action repeated at top and bottom. Ranked 1–10 list. FAQ handles objections. | Repeat the primary CTA at the close. A ranked "needs attention" list. | reCAPTCHA-gated sign-up |
| 84R | Al Jazeera (replaces Bloomberg) | home | Live list of timestamped updates ("Published 10 minutes ago"). Skip links. Numbered "Most popular". | Relative-time live timeline for case activity. | Sponsored section |
| 90R | Substack (replaces Medium) | home | A "start" chooser offering distinct creation types. Category chip row. | A "New…" chooser that offers distinct case types. | Infinite "Load more" for queues |
| I-1 | Wikipedia (replaces NYT; partly from summary) | Main Page | "Jump to content" link. Keyboard shortcut hints in tooltips. Daily featured module. | Shortcut hints. A daily "bookings at risk" card. | Multilingual index |
| I-2 | Hacker News (replaces Guardian) | home | Dense ranked rows: title, source domain, points, age, comments. | Inline row metadata (age, owner, supplier). | No filters |
| I-3 | TechCrunch (replaces BBC) | home | Category, headline, author and relative time on every card. Newsletter picker with an empty-state line. | Relative plus absolute time. Notification preference picker. | Ten-block homepage |
| I-4 | The Conversation (replaces Reuters; partly from summary) | home | Topic-grouped card lists. Byline with affiliation. Edition picker. | Group work by status. Owner and team shown on each row. | Image-dependent cards |
| I-5 | ProPublica (replaces Spotify) | home | "Skip topics list" link. Data-tool cards with one-line descriptions. "Real World Impact". | Skip links past long filter lists. Report tiles. | Donation urgency |
| I-6 | Quanta Magazine (replaces Disney+) | home | Save for later on each card. Saved list with a helper line. Labelled search overlay. | A booking watchlist. | Overlapping newsletter modals |
| I-7 | Vimeo (replaces YouTube; page cut off near footer) | home | Mega-menu grouped by job. Category chips above a grid. "Start free / Pricing / Contact sales" trio. | Status chips above the queue. | Media hero hiding the product |

## J. Government, civic and nonprofit

| # | Site | Pages read | Pattern seen | Use in OpsDesk | Avoid |
|---|---|---|---|---|---|
| 91 | GOV.UK + GOV.UK Design System | gov.uk, design-system.service.gov.uk | Plain headline plus search. Every category has a one-line description. "Is this page useful?" widget. Equal Accept/Reject cookie buttons. Dated "What's new". | One line of plain description per nav destination. Plain-language errors (error summary pattern). | Crown footer |
| 92 | USAGov | home | "How do I …" task list above the fold. "Here's how you know" trust strip. Dated warning banner. | A task list of the top four actions per role. | .gov wording |
| 93 | India.gov.in | home (page was in a maintenance state) | Accessibility toolbar: contrast, text size, spacing. A clear "not available" notice. | A clear "temporarily unavailable" state that names what is down. | Toolbar control set |
| 94 | DigiLocker | home | "Possible reasons → Steps to resolve" FAQ. Verified vs non-verified comparison. Last-updated date. | Error states that list possible reasons and the next step. | Aadhaar flow |
| 95 | Service NSW | home | "Popular pages" next to login. Dated update banners. "Last published" date. The fetched footer showed a load error with a "Reload the footer" action. | Per-component error with a retry, instead of a blank screen. | NSW specifics |
| 96R | GC Design System (redirect target) | /en/ | Component index including Error summary and Stepper. Dated "What's new". Accessibility stated as a promise. | Error summary and stepper in our component set. | Canada branding |
| 97 | Gov.sg | home | "How to identify" an official site. External links say "(opens in new tab)". | Label external links. | National content |
| 98 | NASA | home | Cards show content type, read time and relative date. "Page last updated" with a named owner. "Was this page helpful?". | Type, age and owner on every item. | Space imagery |
| 99 | UNICEF | home | A content-type label and date on each card. Mobile mega-menu with Back. "Report fraud, abuse, wrongdoing". | Item-type labels. | Campaign content |
| 100 | Code for America | home | Hero shows a service-blueprint diagram, not a stock photo. Cookie categories with an equal Deny. Security & Trust Center link. | Show the process diagram in the hero instead of a stock image. | Donation CTAs |

## Blocked and replaced (honest log)

| Original | Why it failed | Replaced by |
|---|---|---|
| PostHog (17) | Only 885 characters, cut off | Retool |
| Sentry (18) | Agent-only stub page | U.S. Web Design System |
| Revolut (26) | HTTP 403 | Airwallex |
| Booking.com (32) | HTTP 202, empty body | Trip.com (after TBO also returned 403) |
| Expedia (33) | HTTP 403 | Navan |
| Skyscanner (34) | Empty shell | Perk |
| Google Travel (35) | Bot verification | Amadeus |
| Tripadvisor (36) | HTTP 403 | Sabre |
| Marriott (37) | HTTP 403, retry after 8 hours | Mews |
| Hilton (38) | Empty shell | Cloudbeds |
| Hyatt (39) | HTTP 403 | Kayak (after SiteMinder also returned 403) |
| DHL (43) | Timed out twice | Samsara |
| FedEx (44) | Access-denied page | Motive |
| UPS (45) | Access-denied page | Freightos |
| project44 (47) | Reader rate-limited | PagerDuty |
| FourKites (48) | Redirect, then rate-limited | incident.io |
| Amazon (52) | HTTP 503 | Allbirds |
| Etsy (53) | HTTP 403 | Target (after Warby Parker also returned 403) |
| eBay (54) | HTTP 403 | Glossier |
| Nike (55) | Redirected to country site | Casper (Best Buy served only a country chooser) |
| Patagonia (58) | Maintenance page | Everlane |
| Sephora (59) | HTTP 403 | Flipkart |
| Oscar (62) | HTTP 403 | Practo |
| Kaiser (63) | Cross-host redirect | Kaiser front door (same organisation) |
| Mayo Clinic (64) | HTTP 403 | Oura (after Doctolib also returned 403) |
| Zocdoc (67) | HTTP 403 | Hinge Health (after Ro also returned 403) |
| Calm (70) | HTTP 403 | BetterHelp (after Hims also returned 403) |
| Khan Academy (73) | Bot challenge | Codecademy |
| Duolingo (74) | Empty shell | DataCamp |
| MasterClass (75) | HTTP 403 | Pluralsight |
| Udemy (76) | HTTP 403 | Educative |
| Skillshare (78) | HTTP 403 | Exercism |
| FutureLearn (79) | HTTP 403 | Scrimba |
| NYT, Guardian, BBC, Reuters (81–83, 85) | Reader refused or 403 | Wikipedia, Hacker News, TechCrunch, The Conversation |
| Bloomberg (84) | HTTP 403 | Al Jazeera |
| Spotify (86) | Client-rendered shell, title only | ProPublica |
| Disney+ (88) | Redirected to a different product | Quanta Magazine |
| YouTube (89) | Footer links only | Vimeo |
| Medium (90) | Reader rate-limited | Substack |
| GC Design System alpha URL (96) | Redirect, then rate-limited | The redirect target, design-system.canada.ca |

Further replacement candidates that also failed: NPR (timeout), The Verge, Wired, Vox, Ars Technica (reader refused), AP News, Smithsonian, REI, Warby Parker, Doctolib, Ro, Hims, SiteMinder, TBO (403), Axios, Muji, Uniqlo (timeout), Sword Health (429), Internet Archive (title only), Best Buy (country chooser), Spotify Web Player (shell only).

## What this research changes for OpsDesk

See `02_DESIGN_RESEARCH_SYNTHESIS.md`. In short, the strongest signals all come from operations, finance and agent products, not consumer sites:

1. **Real product UI beside the headline:** Flexport, Uber Freight, Datadog, Code for America. No stock imagery.
2. **Decision-first queues:** Linear, Airwallex, Samsara, Flexport. Show what needs a human now, ranked by urgency, with a one-line summary above.
3. **Proposal → evidence → approval → audit:** Vercel, PagerDuty, incident.io, Intercom, Navan, Perk, Slack. Approval cards carry booking, policy, cost and reason. The agent states its limits.
4. **Plain public pages with honest claims:** GOV.UK, NHS, USAGov, Brex, Oura. No fake logos or stats, and any figure is dated.
5. **Accessible defaults everywhere:** skip links, pause controls, labelled external links, error summaries, equal-weight consent buttons.
