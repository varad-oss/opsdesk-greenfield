# 18 — Research Comparison and Gap Analysis

**Purpose:** compare the 14–15 Dec research with what we know now, record corrections, re-assess the competitive landscape capability by capability, list new opportunities and name what we still do not know.

---

## 1. Previous approach vs current approach

| Dimension | 14–15 Dec blueprint | Now (15 Dec, greenfield) |
|---|---|---|
| Build strategy | extend the existing prototype; port trustdesk-agent's model layer and policy engine | **greenfield, clean room**; the prototype is reference only; no team code reused (contract §0) |
| Agent | one tool-using loop added to a ticketing app | **agent as the centre**: stateful orchestrator, parallel read-only specialists, deterministic safety core (`20` §2) |
| Past winners | TBO Assemble (3.0) studied; 2.0 winner TBO-One; 2024 winner unknown | 2024 podium identified (voyageVR winner, Trek Tribe, Pacmen); 3.0 podium confirmed by two TBO posts; TBO Assemble's **code** inspected (`19`) |
| 4.0 competitors | 10 OpsDesk repositories sampled | ~20 repositories checked; competition link established per repo; 4 unrelated "OpsDesk" repos excluded (`19` §3.6) |
| Incumbents | pricing and headline resolution rates | workflows and implementation choices: procedures, connectors, deterministic steps, simulations, long-running agents (§3 below) |
| TBO systems | listed automation facts | explicit coordination plan: what OpsDesk consumes, extends and must not duplicate (§4) |
| Team plan | four machines, prototype-centric tasks | three machines, contract-first, GitHub protocol, three self-contained prompts (`21`, `parallel-development/`) |
| Impact model | vendor-fee comparison counted inside "savings" | vendor comparison shown separately; savings limited to labour, penalties, retention, repeat contacts (`03` §5) |

---

## 2. Corrections to earlier statements

1. **All "reuse/port" recommendations are withdrawn** (prototype code, trustdesk-agent model layer and policy engine, agentwal, ai-finance-controller). Sections of the Claude Doc blueprint and its "Agent slice plan" tab that depended on them are marked superseded.
2. **VoyageHacks 2024 winner is known:** Cntrl Alt Explore (IIIT Delhi), very likely with *voyageVR*; second Trek Tribe; third Pacmen (`19` §2). Earlier text said the winner was not found.
3. **Trek Tribe's institute:** TBO's announcement says IIIT-D; IIIT-B's own news says its iMTech students. We follow the institution's account.
4. **TBO Assemble's AI:** the README promotes GPT-4o extraction, but the 12 Mar 2026 code relies on a local multi-strategy parser with OCR and demo fallback data. Lesson changed from "use GPT-4o for documents" to "engineer for reliability; make AI non-blocking".
5. **Impact figures:** the earlier "≈ ₹33 L/month at 30k tickets" included avoided vendor fees. Without them the base case is ≈ ₹8.5 L per 10,000 tickets per month (≈ ₹25 L/month at ~30k). Vendor comparison is now a separate cost line.
6. **GitHub constraint discovered:** protected branches and rulesets on a **private** repository need GitHub Pro/Team; the plan includes the Student Developer Pack route and a fallback (`00` §13).
7. **Architecture:** the earlier single agent with a large toolset is replaced; safety no longer depends on prompts.

---

## 3. Competitive landscape, re-assessed by capability

**Who:** Sierra (Agent OS), Decagon (Agent Operating Procedures), Fin (formerly Intercom, part of Salesforce since Sep 2026), Zendesk AI agents, and travel majors' in-house agents (Expedia, Booking Holdings, Airbnb).

| Capability | What the leaders do well | Where they leave room (for a TBO B2B desk) | OpsDesk's answer |
|---|---|---|---|
| **Agentic capability** | Sierra's Agent OS defines behaviour, connects agents deterministically to systems of record and learns from interactions; long-running agents keep context across days or months and can act first on disruptions | horizontal platforms; travel B2B specifics (TBOH, LCD, supplier triangle) must be built by the customer | travel-native playbooks, LCD-aware policy engine, supplier loop built in |
| **Tool execution** | Fin chains API/MCP data connectors with business rules and offers code steps when outputs must be deterministic; Decagon compiles natural-language procedures into validated, code-backed workflows | execution semantics (quotes, consent binding, initiated vs confirmed vs verified) are left to each customer's integration | Transactions ledger with quote hash, idempotency and verification as a first-class system |
| **Multi-turn** | procedures guide customers step by step; simulations test conversations before launch | B2C chat patterns; little support for multi-issue messages that need parallel investigation | multi-issue NLU, one ticket per issue, parallel specialists, conditional consent |
| **External integrations** | connectors to Stripe, Shopify, Linear; Zapier MCP for Fin (2026) | no travel supplier network; no B2B agency tenancy model | mocks of booking system, supplier systems, flight status and advisories behind production-shaped adapters |
| **Context and memory** | Sierra emphasises continuity across the customer lifecycle | memory of a B2C customer, not of an agency with many travellers and bookings | case file + tools re-reading systems of record; no free-text long-term memory of people |
| **Document processing** | general attachment handling | no validation against bookings and policies | extraction + validation + corroboration + injection defence |
| **Customer retention** | Sierra reports retention outcomes (e.g., plan retention uplift) and prices on outcomes such as saved memberships | retention can drift into dark patterns | retention only after the requested action, policy-generated offers, tested guardrail |
| **Supplier communications** | — (B2C focus) | no structured supplier asks/answers | side conversations with explicit recipients, waiver requests, supplier portal |
| **Escalation** | handoff to human agents inside the help desk | briefs are summaries | structured handoff brief with evidence, calculations and next steps |
| **Policy enforcement** | procedures + guardrails; Decagon adds guardrails for sensitive operations | policies live in prompts/procedures; money rules depend on implementation | policy engine + ledger checks in code; consent and approval thresholds |
| **Auditability** | Decagon shows reasoning with runtime/latency; Git-based versioning | audit of business transactions left to customer systems | append-only audit of every tool call, consent and state change, linked to tickets |
| **Operational analytics** | resolution analytics, recommendations for new procedures | travel-ops metrics (LCD misses, refund ageing, disruption impact) absent | themes, SLA/LCD risk, disruption impact, agent eval panel |
| **Pricing signal** | outcome pricing: Fin from $0.99 per outcome; Zendesk $1.50 committed / $2.00 pay-as-you-go per automated resolution, counting only LLM-verified resolutions since May 2026; Sierra outcome-based, unpublished | cost grows with volume; travel-specific build still needed | target cost per resolved case measured by our evals and shown against these prices |

**Travel majors (in-house):** Expedia's AI service agent handles more than 143 million conversations a year and helps over half of travellers self-serve; its partner Virtual Agent lets travel agents manage property bookings and check refund status; Expedia credited its servicing agent during the 2026 Middle East conflict disruption. Booking Holdings lets customers cancel through agentic AI and reported lower service cost per booking while volumes grew. Airbnb resolves over 40 % of guest issues without an agent. Expedia's own survey found 40 % of travellers worry about poor service if something goes wrong after an AI-made purchase — **trust is the gap**, which is why OpsDesk shows its work (investigation board, sources, exact quotes, verification).

**Conclusion:** the strongest products are horizontal AI platforms or B2C in-house systems. A TBO-specific desk wins on (1) travel B2B semantics (agency tenancy, TBOH linkage, LCD-aware SLAs, the supplier triangle), (2) transaction-grade safety, and (3) visible, evidence-backed reasoning. OpsDesk is informed by Decagon/Fin's "procedures backed by code" and Sierra's "deterministic connection to systems of record", without cloning any of them.

---

## 4. TBO's existing systems: coordinate, do not duplicate

| TBO capability (public sources) | OpsDesk relationship |
|---|---|
| Automated workflows resolve ~33 % of customer-initiated tickets, ~75 % of supplier-initiated, 72 % system-generated (FY26 annual report); ~45k customer-initiated tickets/month (Dec 2025 investor deck) | OpsDesk targets the **remaining two-thirds** of customer-initiated cases — multi-issue, judgement-heavy, money-moving ones |
| Supplier-notification automation (45 % auto-processed at 99.5 % accuracy, Q3 FY25) | **consume** its outputs as events (schedule changes, cancellations) to open proactive cases and feed disruption detection; never re-parse supplier notifications |
| AI voice bots for special requests (~70 %) and an outbound voice bot | **accept** voice-bot transcripts as case inputs; the agent can trigger outbound calls through that system later (adapter) |
| TBO Connectors for ChatGPT and Claude (agencies query inventory from AI assistants) | **mirror the pattern**: OpsDesk's tool registry is MCP-ready, so agencies could resolve service cases from the same assistants later |
| Booking engine and hotel API (`CancelPolicies`, `LastCancellationDeadline`) | **system of record** — OpsDesk calls it; it never stores a competing booking truth (mocked in the prototype behind the same adapter) |

---

## 5. Additional opportunities found

1. **Disruption-to-resolution:** turn a detected disruption (airspace closure) into a bulk plan of quotes, outreach and waivers for every affected booking (P1 in the plan).
2. **Outcome-cost story:** measured ₹ per resolved case vs per-resolution vendor prices.
3. **Supplier waiver acceleration:** structured asks with evidence shorten waiver cycles; measurable as time-to-waiver.
4. **Agency transparency as a trust feature:** the investigation board answers the trust gap travel brands report.
5. **Evals as governance:** a visible scenario suite with zero-tolerance safety counters — a differentiator for a TBO decision-maker.
6. **Staff copilot:** the same agent powers ops agents on human-handled cases (summaries, next action, drafts).

---

## 6. Unresolved research gaps

| Gap | Why it matters | How we handle it |
|---|---|---|
| What won VoyageHack 3.0 (Team Travelers) | the most recent winning pattern | ask mentors/past finalists; our strategy relies on cross-edition patterns |
| TBO's actual handling time and cost per ticket | impact model inputs (we assume 12 min, ₹500/h loaded) | state assumptions and show sensitivity (conservative/base/ambitious) |
| Real waiver approval rates and supplier response times | realism of the flagship | present as scenario, not claim |
| Real LLM latency and cost for our flow | business case and demo pacing | measured by evals on D6 (live pass^3) |
| 4.0 finalists and judges | competitive positioning | assume a strong agentic competitor exists |
| TBO's internal service tooling beyond public sources | integration story | phrase as adapters and coordination, not replacement |

---

## Sources

- Sierra: [Contrary Research — Sierra (Apr 2026)](https://research.contrary.com/report/sierra) · [Skift — AI agents and the time between trips (Sep 2026)](https://skift.com/2026/09/04/ai-agents-travel-customer-lifecycle/) · [Skift — scaling AI agents in travel](https://skift.com/category/travel-ai/)
- Decagon: [Agent Operating Procedures](https://decagon.ai/product/aop) · [From SOPs to AOPs (Nov 2025)](https://decagon.ai/blog/from-sops-to-agent-operating-procedures) · [AOP module](https://decagon.ai/modules/aops)
- Fin: [Procedures and data connectors explained](https://fin.ai/help/en/articles/13976198-fin-procedures-and-data-connectors-explained) · [Procedures and Simulations update](https://intercom.com/blog/procedures-simulations-updates) · [AI agents that take action](https://www.intercom.com/learning-center/ai-agents-that-take-action) · [Zapier MCP connector (Jul 2026)](https://www.intercom.com/changes/en/150988-zapier-mcp-connector) · pricing and Salesforce acquisition as recorded in the 14 Dec blueprint (intercom.com/pricing; investor.salesforce.com)
- Zendesk pricing (eesel, checked 29 Nov 2026) as recorded in the 14 Dec blueprint
- Travel majors: [Expedia newsroom — AI service agent](https://www.expedia.com/newsroom/?p=49550) · [Expedia TAAP Virtual Agent](https://taapacademy.expediagroup.com/step-by-step-guide/getting-additional-support/using-the-virtual-agent) · [Hotel Dive — Expedia Q1 2026](https://www.hoteldive.com/news/expedia-ai-enhance-customer-support-acquire-new-customers/819968/) · [Hospitality Net — Expedia AI Trust Gap](https://www.hospitalitynet.org/news/4131919) · [CX Dive — Booking Holdings Q3 2026](https://www.customerexperiencedive.com/news/booking-holdings-credits-ai-better-booking-customer-service-cx/873806/) · [PYMNTS — Booking service cost per booking](https://www.pymnts.com/?p=3494378) · [ByteByteGo — AI support in travel](https://blog.bytebytego.com/p/ai-customer-support-at-scale-the)
- TBO: [FY26 annual report (BSE filing)](https://www.bseindia.com/xml-data/corpfiling/AttachHis/96ad07f4-aa99-487d-930e-0c39b9a07604.pdf) · [Investor presentation, 12 Dec 2025](https://tbo-static-files.s3.eu-west-1.amazonaws.com/tbo-investor-relations/Stock-Exchange/2026/InvestorPresentation-A-12dec2025.pdf) · [TBO Connectors](https://www.tbo.com/tbo-connectors) · Inc42 (Apr 2025) and Q3 FY25 results coverage as recorded in the 14 Dec blueprint
- GitHub plans: [About protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)
