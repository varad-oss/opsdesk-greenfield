# 19 — VoyageHack Winners and Finalists: Historical Analysis

**Research window:** 14–15 Dec 2026. **Method:** official TBO pages and competition listings (tbo.com, Unstop, HireToday), posts by TBO HR and leadership on LinkedIn, institute news, team members' profiles and résumés, GitHub repositories (README **and** code where accessible), and cloned repositories inspected locally as untrusted data. Nothing was copied from any project.

**Evidence levels used below**

| Level | Meaning |
|---|---|
| **Confirmed** | Stated by TBO (official page or a TBO employee's announcement) or by the team's institution |
| **Corroborated** | A team member's own account that is consistent with a confirmed placement (e.g., repository contributors match the announced team) |
| **Claimed** | Self-declared in a README or profile, not confirmed by TBO |
| **Not found** | Searched for and not publicly available |

---

## 1. Editions at a glance

| Edition | Dates | Funnel | Prizes | Format and judging | Sources |
|---|---|---|---|---|---|
| **VoyageHacks 2024** (1st) | 3 Nov 2023 – 20 Jan 2024; finale at TBO's Gurugram office | 7 finalist teams of 3–5 | ₹5 L or Maldives trip / ₹2 L or Andamans / ₹1 L or Goa | multi-round shortlisting; finale pitch to senior leadership | tbo.com/engagement/hackathon2024; TBO LinkedIn life page; IIIT-B Naviiina (Feb 2024) |
| **VoyageHack 2.0** | registration closed 18 Dec 2024; finale 13 Feb 2025, Gurugram | 13,000+ registrations · 800+ ideas · 40+ prototypes · 17 finalists in 5 teams | ₹3 L or international trip / ₹2 L / ₹1 L; finalists guaranteed paid internships | idea → prototype → finale | Unstop listing; TBO LinkedIn and Glassdoor updates |
| **VoyageHack 3.0** | idea round 5 Jan – 8 Feb 2026 (2-slide deck); prototype round 11 Feb – 2 Mar 2026 (10-slide deck + GitHub code + documentation + video); finale 16 Mar 2026 (planned 10 Mar), Gurugram | 11,000+ registrations · 800+ ideas · 46 working prototypes · 5 finalist teams | ₹3 L / ₹2 L / ₹1 L; internship interviews/PPIs | judged on potential impact, technical feasibility, innovation, adoption risk | Unstop listing; TBO HR posts (Bisma Rais, Mohammad Afsar) |
| **VoyageHack 4.0** (current) | registration 26 Oct – 12 Nov 2026; prototype round ends 24 Dec 2026; finale reported 8 Jan 2027 | 17,688 registrations · 4,427 complete teams · 1,806 idea submissions; shortlist revealed 1 Dec 2026 | ₹6 L pool (₹3 L / ₹2 L / ₹1 L); internship interviews/PPIs | idea deck → prototype + source + docs + explainer video → jury finale; criteria: potential impact, implementation and technical feasibility, innovation, adoption risk and feasibility, prototype quality, alignment with objectives | HireToday 40000244; Unstop; TBO HR Director post |

TBO's FY25 annual report describes VoyageHack as a programme to attract young talent, and several finalists later interned at TBO (e.g., a 2024 winning-team member and a 2.0 winning-team member). The competition doubles as recruitment: judges look for people who can build real product.

---

## 2. Comparative table of identified winners and finalists

| Edition | Place | Team | Project | Problem framing | What they built | AI | Evidence |
|---|---|---|---|---|---|---|---|
| 2024 | **1st** | Cntrl Alt Explore (IIIT Delhi) | **voyageVR** (very likely) | Travellers cannot "try" a destination or a hotel room before buying | Meta Quest 2 VR app in Unity/C#: fly to any coordinates in Google Photorealistic 3D Tiles (Cesium ion); companion hotel-room tour before booking | None evident | Placement **confirmed** (TBO post); project **corroborated** (repo contributors = announced team; résumé names it the VoyageHacks prototype) |
| 2024 | 2nd | Trek Tribe (IIIT-B; TBO's post says IIIT-D) | GenAI "Mashups" planner | Packages and itineraries are slow to assemble | AI-generated, editable visual itinerary workflow with budget constraints, live TBO flight/hotel APIs, recommender, RAG chatbot | GenAI + RAG + recommender | **Confirmed** (TBO post; IIIT-B news) |
| 2024 | 3rd | Pacmen (IIIT-B) | — | — | — | — | Placement **confirmed**; project **not found** |
| 2024 | finalist | (Akash Waitage's team) | TBOSnap | Immersive pre-trip preview | VR travel app | — | **Claimed** (team member post) |
| 2.0 | **Winner** | Team Veltrix (KIIT) | **TBO-One** | Travel agents lack a CRM wired to their supplier inventory | AI travel CRM for agencies: package management synced with TBO inventory, ML customer profiling and package recommendations, WhatsApp/SMS/email campaign automation, role-based access | classic ML (scikit-learn) | **Corroborated** (two team members' profiles state "Winner"; backend repo) |
| 2.0 | runners-up | — | — | — | — | — | **Not found** |
| 3.0 | **Winner** | Team Travelers | — | — | — | — | Placement **confirmed** (two TBO HR posts); project **not found** |
| 3.0 | 1st RU | IIITDards (IIIT Delhi) | **TBO Assemble** | Group travel (MICE, weddings) is run on spreadsheets and email; room blocks leak revenue through attrition | "Operating system for group travel": contract/invite upload → structured event data → branded microsite; room-block allocator; attrition tracking with ₹ at risk and nudges; add-on bundling and invoices; QR check-in; analytics; English/Hindi; reset-able live demo | document extraction (README: GPT-4o; code: local multi-strategy parser) | Placement **confirmed**; repository **inspected** |
| 3.0 | 2nd RU | 404 Not Found (IIIT Delhi, per idea-round list) | — | — | — | — | Placement **confirmed**; project **not found** |
| 3.0 | finalist | (Nidhi Patel's team) | possibly "TBOAnalytica" | analytics | LangGraph + Pinecone multi-agent debate (per profile) | multi-agent | **Claimed** (profile says Top 5; project link to the competition not confirmed) |

---

## 3. Case studies

### 3.1 VoyageHacks 2024 winner — Cntrl Alt Explore, *voyageVR*

- **Business problem:** buying travel is buying something you cannot see; previews reduce uncertainty for travellers and help agents sell.
- **Product:** a VR headset experience: enter a destination and explore it in photorealistic 3D; a sub-project lets a traveller walk through a hotel room before booking.
- **Implementation:** Unity and C#, Cesium for Unity streaming Google Photorealistic 3D Tiles, Meta Quest SDK; repository created end of January 2024 with a demo video.
- **Demonstration:** a headset in the room is unforgettable; judges experience the product physically rather than watching slides.
- **Differentiation:** novelty and sensory impact; very little competition from typical web-app entries.
- **What made it win (inference):** the first edition invited open ideas; a tangible, emotional demo stood out among dashboards.
- **Transferable lesson for OpsDesk:** make the core experience *felt* in seconds. Our equivalent is the live Investigation board where the judge watches the agent check flight status, policy, documents and the supplier in parallel — not a slide describing it.
- **Irrelevant to us:** VR, consumer-facing tourism.

### 3.2 VoyageHacks 2024 second place — Trek Tribe, GenAI "Mashups" planner

- **Problem:** assembling packages and itineraries is manual and slow for agents.
- **Product and implementation:** GenAI drafts a visual itinerary the user can edit (drag and drop, budget limits), fed by live TBO flight and hotel APIs, with a recommender learning from history and a RAG chatbot.
- **Differentiation:** used TBO's own APIs, so the solution looked adoptable rather than hypothetical.
- **Lesson:** grounding in TBO's systems signals feasibility. OpsDesk's mocks mirror TBO concepts (TBOH, `CancelPolicies`, LCD) and we name the production API mapping in the deck.

### 3.3 VoyageHack 2.0 winner — Team Veltrix, *TBO-One*

- **Problem:** TBO's customers are travel agencies; their own sales operations (customers, packages, campaigns) live outside TBO.
- **Product:** a CRM for agencies tied to TBO inventory: packages, customer profiles, ML recommendations, multi-channel campaigns, roles.
- **Implementation:** Node/Express/MongoDB/Redis backend with a Flask/scikit-learn service and messaging integrations (from the backend repository and README).
- **Differentiation:** chose TBO's B2B customer as the user and connected the idea to TBO's revenue (more agency sales → more TBO bookings).
- **Lesson:** winners frame value for TBO's business, not for an abstract traveller. OpsDesk must quantify TBO's operating cost, missed-LCD penalties and retained bookings, and show who in TBO uses it.

### 3.4 VoyageHack 3.0 first runner-up — IIITDards, *TBO Assemble*

- **Problem:** group bookings (MICE, weddings) are high-value and operationally painful; attrition on room blocks costs money; organisers juggle contracts, guest lists and payments by hand.
- **Product:** upload a hotel contract and an invitation → the system extracts the event, rooms and terms → generates a branded microsite for guests → allocates rooms (manual or automatic with reasons) → tracks attrition with ₹ at risk and countdowns → sends nudges → bundles add-ons, issues invoices → QR check-in → analytics; bilingual; one-click demo reset; live deployment.
- **Implementation (inspected):** Next.js with Prisma and SQLite, about 30 API route modules and 17 data models in the repository snapshot of 12 March 2026. The README promotes GPT-4o extraction, but in that snapshot the document pipeline is a local multi-strategy parser (pdf-parse, OCR with tesseract.js, spreadsheet and Word readers, regex field extraction) explicitly designed to work without an AI provider, and the AI module ships fallback demo data.
- **Demonstration and communication:** a "3 days → 30 minutes" style headline, money at risk in rupees, a complete organiser-to-guest flow, and a demo that always works.
- **Differentiation:** completeness of one real workflow end to end, business metrics on screen, and engineering for demo reliability (deterministic parsing, reset, deployment).
- **Lesson for OpsDesk:** (1) one coherent workflow beats many shallow screens; (2) the AI must not be a single point of failure in a live demo — we use replayable recordings and deterministic safety logic; (3) show rupees, not features.
- **Opportunity it reveals:** document intelligence impressed judges even when mostly deterministic; OpsDesk goes further by *validating* documents against bookings and corroborating them with authoritative sources, which TBO Assemble does not attempt.

### 3.5 VoyageHack 3.0 winner and second runner-up

Team Travelers (winner) and 404 Not Found (second runner-up) are confirmed by two TBO HR posts, but no project description, repository, deck or video was found after targeted searches on LinkedIn, GitHub, Unstop and the web. We do not speculate about their content. This is the largest remaining research gap (§7).

### 3.6 VoyageHack 4.0 — publicly identifiable OpsDesk teams

Finalists for 4.0 are not public. We searched GitHub broadly and inspected repositories; a repository counts as an OpsDesk entry only when its README or code refers to VoyageHack 4.0 / TBO OpsDesk.

| Repository | Evidence of competition link | What it shows | AI depth |
|---|---|---|---|
| `aditiraj0129-netizen/ops_desk_tbo` (Team Voyawin) | README names the team and TBO OpsDesk | strong foundations: Postgres RLS tenancy, sessions, append-only events, idempotency, in-transaction job queue, CSV export | none yet |
| `baishnabisamal/OpsDesk` | README references the PS | very broad test suite (800+ API tests), outbox, WebSockets, trained intent model | classic ML |
| `doooooodlesssss/opsdesk` | README references the PS | Django/React; provider-agnostic LLM with PII redaction and a number-grounding check; AI briefings | moderate, safety-aware |
| `yashpatadiya1724-cmyk` OpsDesk | README references the PS | two-tier routing, LCD in hotel time zone, Gemini fallback for intent | light |
| `a-nnurag/voyagehackdemo` | README: "TBO VoyageHack" OpsDesk MVP | booking-keyed cases, SLA tied to trip dates, assistant limited to the agency's own bookings, demo personas | light assistant |
| `KrishChadha001/opsdesk-travel-support` | README references the PS | hosted demo, Next.js/NestJS, records-based summaries | none in demo |
| `Adithkp03/OpsDesk` | README references the PS | realtime, webhooks, CSAT, macros, benchmarks | none |
| `chilukalanagashivabhavani/opsdesk` | README references the PS | one LLM call for insights | minimal |
| `gauravt2028d-hue/VOYAGEHACK-3.0_IIM_BG` | repository name/README reference VoyageHack | Next.js + Prisma OpsDesk, mentions OpenAI/Gemini | light |
| `Karthikeyan-2001/zendesk` (Team 404 Error) | README | round-1 deck and video only | — |
| `ravivarmakompally9/opsdesk`, `Shiv123440/opsdesk-tbo`, `RudranshKh/OpsDesk`, `peter14l`, `aniruddh18122006-cyber` | README mentions challenge or PS | starters to mid-size apps | minimal |
| `dron-io/tbo-smartdesk-zendesk-` | description only (claims large % savings) | empty repository | — |
| `harishlohar93/opsdesk`, `Satvik182/OpsDesk`, `Harsh-1598/opsdesk`, `Bonaeineza31/opsdesk` | **no** VoyageHack reference — IT help desks/incident trackers named OpsDesk | unrelated; excluded | — |

**Reading of the 4.0 field:** most public OpsDesk entries implement the MVP ticketing features with little or no agentic AI; the strongest engineering entries (Voyawin, baishnabisamal) focus on platform correctness; the most safety-aware AI entry (doooooodlesssss) uses an LLM for briefings with redaction and number checks. **No public entry executes a consented, verified multi-step resolution with suppliers, documents and policies.** Private repositories and finalists we cannot see may be stronger; we assume at least one finalist will have a polished agent demo.

---

## 4. Success patterns across editions

1. **TBO-centric value.** Winners position the product inside TBO's business (agency sales, group revenue, adoption through TBO APIs) and quantify it.
2. **One complete, memorable workflow.** voyageVR's headset moment, TBO-One's agency CRM loop, TBO Assemble's contract-to-check-in flow.
3. **Demo reliability is engineered.** Reset buttons, deployed links, deterministic fallbacks.
4. **Evolution of what wins:** 2024 rewarded consumer novelty (VR); 2.0 and 3.0 rewarded **B2B operational products** for TBO's agents with AI used where it removes manual work, framed in money and time.
5. **Feasibility signals:** using TBO concepts and APIs, realistic data, roles and permissions.
6. **Talent signal:** finalists were offered internships — judges also evaluate whether the team truly built and understands the system (the PS says finalists are questioned individually).

## 5. What distinguishes each kind of project

| Kind | Typical signs | Wins when |
|---|---|---|
| **Technically complete** | all MVPs, tests, clean architecture, deployment | combined with a story; alone it reads as "a good ticketing app" |
| **Genuinely innovative** | a capability others do not have (VR preview; agentic resolution) | the innovation is central, works live, and is clearly useful |
| **Business-oriented winner** | the user is TBO or its agencies; ₹ and hours on screen; adoption path through existing TBO systems | the numbers are credible and tied to a real workflow |
| **Compelling final-round demo** | a 60-second "wow" moment, then proof (metrics, edge cases), then calm answers about scale and risk | the demo never breaks and the team can explain every part |

---

## 6. How OpsDesk should be designed and presented to win

**Principle to translate (not copy):** previous winners made one high-value TBO workflow *complete, visible and measurable*. For OpsDesk that workflow is **the post-booking service case** — the single largest operational cost behind TBO's ~45,000 customer-initiated tickets a month, of which TBO's FY26 report says about a third are resolved by automated workflows.

1. **Build the flagship as the product, not as a feature.** One agency message with three problems resolved in front of the judges: understood, investigated in parallel, document validated, honest options with exact rupees, conditional consent, supplier waiver loop, execution, verification, follow-up and a human handoff — every MVP visibly used along the way (contract §16, `07_DEMO_STRATEGY.md`).
2. **Make it felt in the first 30 seconds:** the live Investigation board is our equivalent of voyageVR's headset moment.
3. **Show trust, not just intelligence:** consent bound to the exact quote, "initiated vs completed", agency isolation through the agent, injection resistance — the things a TBO decision-maker worries about before letting AI touch bookings and money. None of the public 4.0 entries demonstrates these.
4. **Speak TBO's numbers:** cost per resolved case vs Zendesk ($1.50–$2.00) and Fin ($0.99) outcome pricing; penalties avoided by LCD-aware SLAs; refunds and cancellations handled without human touch; impact model in `03_PRODUCT_STRATEGY.md`.
5. **Show adoption feasibility:** the mocks map to TBO concepts (TBOH, `CancelPolicies`, `LastCancellationDeadline`), suppliers keep using a portal, humans keep a full console, and OpsDesk coordinates with TBO's existing automation (supplier-notification processing, voice bots, TBO Connectors) instead of replacing it.
6. **Engineer demo reliability like TBO Assemble did, then go further:** replayable model recordings, `demo-reset` in under 20 seconds, deployed staging, and a scripted fallback path — plus evals that prove the agent's behaviour across 40+ scenarios.
7. **Be ready for individual questioning:** each of the three developers owns and can explain one workstream (`21` §9).

---

## 7. Limitations and research gaps

| Gap | Effort made | Effect on conclusions |
|---|---|---|
| VoyageHack 3.0 winner (Team Travelers) and 2nd runner-up (404 Not Found) projects | LinkedIn posts, GitHub search, Unstop, web search | We cannot say what won 3.0; our 3.0 lessons rest on the first runner-up |
| VoyageHack 2.0 runners-up | listing, posts, web search | 2.0 lessons rest on the winner |
| 2024 third place (Pacmen) project | searches by team name and members | minor |
| Demo videos of past finalists | none found public | demo-style lessons are inferred from READMEs and posts |
| 4.0 finalists and private repositories | public GitHub only | the real competition may be stronger than the public field |
| TBO Assemble live deployment | README link noted; not re-verified as live | none for conclusions |

A useful next step, if time allows: ask TBO mentors (or past finalists in the team's network) what the 3.0 winner showed, and check the VoyageHack 3.0 finale photos/posts for slide titles.

---

## Sources

- [TBO VoyageHacks 2024 page](https://www.tbo.com/engagement/hackathon2024/) · [TBO LinkedIn life page](https://in.linkedin.com/company/tbo-com/life) · [IIIT-B Naviiina, Feb 2024](https://naviiina.iiitb.ac.in/featured-story-in-february-2024/iiit-b-students-develop-award-winning-travel-solution-at-voyagehacks-hackathon/) · [Yugayu Garg (TBO post on 2024 winners)](https://www.linkedin.com/in/yugayu-garg-47a001225/) · [voyageVR repository](https://github.com/lakshaybhushan/voyageVR) · [Lakshay Bhushan résumé](https://lakshaybhushan.vercel.app/docs/Resume.pdf) · [Akash Waitage (TBOSnap finalist post)](https://www.linkedin.com/in/akashwaitage/)
- [VoyageHack 2.0 on Unstop](https://api.unstop.com/competitions/voyagehack-20-tbocom-1251347) · [Prityanshu Singh profile](https://github.com/PrityanshuSingh/PrityanshuSingh) · [TBO-One backend](https://github.com/PrityanshuSingh/TBO-One-Backend)
- [VoyageHack 3.0 on Unstop](https://api.unstop.com/competitions/voyagehack-30-tbocom-1617332) · [Bisma Rais (TBO) post](https://www.linkedin.com/in/bisma-rais-a772a3aa/) · [Mohammad Afsar (TBO) post](https://www.linkedin.com/in/mohammad-afsar-0877b28b/) · [TBO Assemble repository](https://github.com/WarHawkADI/tbo-assemble)
- [VoyageHack 4.0 on HireToday](https://www.hiretoday.in/competitiondetails/40000244) · [VoyageHack 4.0 on Unstop](https://unstop.com/competitions/crp-voyagehack-40-tbocom-1774031) · repositories listed in §3.6
- [TBO FY25 Annual Report](https://tbo-static-files.s3.eu-west-1.amazonaws.com/tbo-investor-relations/Financial-Reporting/Annual-Report/2024-2025/Annual%20Report_FY-24-25.pdf)
