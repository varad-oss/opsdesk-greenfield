# 03 — Product Strategy (regenerated for the greenfield, agent-centred OpsDesk)

## 1. The problem worth solving

TBO serves travel agencies at scale (Q2 FY27: GTV ₹11,695 Cr, revenue ₹866 Cr, hotels GTV ₹7,889 Cr; 32,412 monthly transacting buyers). After booking, agencies raise service cases — cancellations, amendments, refunds, reconfirmations, disruptions. TBO's December 2025 investor deck shows about 45,000 customer-initiated tickets a month, and its FY26 annual report says automated workflows resolve about a third of customer-initiated tickets (versus about three-quarters of supplier-initiated ones). The remaining cases are the expensive ones: several issues in one message, money at stake, policies with time-zone deadlines, suppliers to chase, documents to check.

What goes wrong today, in the PS's own terms: tickets are isolated (no linkage by agency and TBOH), routing is FIFO, supplier threads lose recipients on transfer, SLAs ignore check-in and the last cancellation deadline (LCD), escalation is ad hoc, and themes are invisible.

## 2. Users and jobs

| User | Job to be done | Today | With OpsDesk |
|---|---|---|---|
| Agency staff | "Fix my client's trip problem fast and tell me exactly what it costs" | fill forms, wait, chase | describe it once; watch the investigation; choose with exact rupees; approve in one card |
| TBO ops agent | "Resolve the case right the first time" | re-collect context across systems | receive investigated, linked, routed cases with evidence and a proposed next step |
| Escalation Manager | "Step in only where judgement or authority is needed" | vague escalations | escalations with brief, calculations, what was tried; approvals for high-value operations |
| Ops lead | "Know where cost and risk come from" | no themes, no LCD risk view | themes, LCD/SLA risk, disruption impact, agent quality and cost |
| Supplier | "Answer TBO's asks quickly" | free-text email chains | structured asks with evidence in a portal |

## 3. Value proposition

**For TBO:** a service desk where an operations agent resolves the judgement-heavy third and the multi-issue cases end to end, safely, while the platform gives humans linked, routed, SLA-aware cases for the rest.

**Pillars**

1. **Resolution, not deflection** — the agent completes multi-step operations (quote → consent → execute → verify) instead of answering FAQs.
2. **Evidence and honesty** — every claim has a source; exact charges; a requested cancellation is shown first; initiated vs completed is explicit.
3. **Travel B2B native** — TBOH linkage, LCD in hotel time, supplier triangle, agency isolation.
4. **One safety core** — the Transactions ledger governs humans and AI alike (consent bound to the quote, approvals, idempotency, audit).
5. **Measured** — an evaluation suite with zero-tolerance safety counters and cost per resolved case.

## 4. Positioning

| Alternative | What it is good at | Why OpsDesk for TBO |
|---|---|---|
| Zendesk AI agents, Fin, Decagon, Sierra | horizontal AI agents with procedures, connectors and outcome pricing | TBO would still have to build travel B2B semantics, the supplier loop and transaction-grade safety; OpsDesk ships them, and its unit cost is measured per case (§5) |
| Expedia / Booking in-house agents | B2C self-service at huge scale | proof the approach works in travel; OpsDesk applies it to TBO's B2B agency model |
| TBO's existing automation (supplier-notification processing, voice bots, TBO Connectors) | high-volume structured flows | OpsDesk **coordinates** with them: consumes supplier events, accepts voice transcripts, mirrors the connector pattern; it targets the cases those systems do not resolve (`18` §4) |
| Other VoyageHack 4.0 OpsDesk entries (public) | MVP ticketing, some platform rigour, light AI | none publicly executes consented, verified multi-step resolutions with suppliers and documents (`19` §3.6) |

## 5. Business impact model (assumptions explicit)

Per 10,000 customer-initiated tickets a month. Assumptions: 50 % of cases eligible for agent handling; 40 % of those resolved end to end (base); 12 minutes average handling; ₹500 loaded cost per agent-hour; the agent saves 30 % of handling time on cases humans still own; 20 % of tickets are cancellations, 3 % of which today miss an LCD at ₹6,000 average penalty, half avoided with LCD-aware SLAs; 5 % of cancellations retained through honest alternatives at ₹30,000 booking value and 6 % take rate; 15 % repeat contacts, one third avoided. Source model: `impact.py` in the research workspace.

| Monthly value per 10k tickets | Conservative | Base | Ambitious |
|---|---|---|---|
| Cases resolved end to end by the agent | 1,000 | 2,000 | 3,000 |
| Agent hours saved | 470 h | 880 h | 1,160 h |
| Labour saving | ₹2.35 L | ₹4.40 L | ₹5.80 L |
| LCD penalties avoided | ₹0.90 L | ₹1.80 L | ₹2.70 L |
| Retained-booking revenue (take) | ₹0.72 L | ₹1.80 L | ₹2.88 L |
| Repeat contacts avoided | ₹0.50 L | ₹0.50 L | ₹0.50 L |
| **Total** | **₹4.47 L** | **₹8.50 L** | **₹11.88 L** |

At roughly 30,000 customer-initiated tickets a month that automation does not resolve today (≈ two-thirds of ~45k), the base case is about **₹25 L a month (≈ ₹3 Cr a year)**.

**Cost line (separate, not counted above):** buying the same 2,000 automated resolutions from a per-resolution vendor would cost about ₹2.6 L a month at Zendesk's $1.50 committed price or ₹1.7 L at Fin's $0.99 (₹88/USD); OpsDesk's model cost is targeted at ₹5–12 per resolved case (≈ ₹0.1–0.24 L), to be confirmed by the live eval run on D6. These are estimates for discussion, not TBO data.

## 6. Adoption path

1. **Shadow mode:** the agent investigates and drafts; humans approve every operation (ledger approval policy `always`).
2. **Assisted mode:** low-risk operations (₹0 charge, reconfirmations, refund status) execute with agency consent; everything else needs approval.
3. **Autonomous within thresholds:** approval only above `OPSDESK_APPROVAL_THRESHOLD_INR`; weekly eval runs gate playbook changes.
Integration order: booking/policy APIs → supplier channel → refund ledger → voice and notification events.

## 7. Success metrics (for the demo and for TBO)

| Metric | Demo evidence |
|---|---|
| Autonomous resolution rate on the scenario mix | eval panel |
| Zero unconsented or duplicated transactions; zero cross-agency leaks | eval hard-constraint counters (must be 0) |
| Time to resolution for F1 | live timer on the investigation board |
| LCD misses avoided | SLA view + journey D |
| Cost per resolved case (₹) | eval panel vs vendor prices |
| Handoff completeness | brief sections filled |

## 8. What we will not build for the prototype

Voice, real payments, real PII, multi-currency, email ingestion, general web browsing, fine-tuning, autonomous agent-to-agent negotiation. Each appears in the roadmap slide as a next step, not as a demo claim.

## 9. Alignment with judging criteria

| Criterion (VoyageHack 4.0) | Where we score |
|---|---|
| Potential impact | §5 model; TBO ticket volumes; LCD penalties; retention |
| Implementation and technical feasibility | working end-to-end flagship; modular monolith; mocks shaped like TBO APIs; evals |
| Innovation | agent with parallel investigation, document validation, conditional consent, supplier loop, verification |
| Adoption risk and feasibility | shadow → assisted → autonomous path; one safety core; coordination with TBO systems |
| Prototype quality | deployed staging, reset, replay, tests and CI |
| Alignment with objectives | every MVP and journey (`02`) plus the mentor's agentic requirements |
