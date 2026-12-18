# 04 — System Architecture (regenerated)

Detailed design: `20_GREENFIELD_PRODUCT_AND_AGENT_ARCHITECTURE.md`. Exact interfaces: `parallel-development/01_SHARED_ENGINEERING_CONTRACTS.md`. This page is the one-screen view for judges and reviewers.

## 1. Components

```mermaid
flowchart TB
  subgraph Clients
    A[Agency portal<br/>Assistant · tickets · bookings]
    O[Ops console<br/>queues · ticket workspace · EM queue · insights · exports · approvals · disruptions]
    S[Supplier portal<br/>structured asks · waivers]
  end
  subgraph Backend["FastAPI modular monolith (schema per module, enforced import boundaries)"]
    subgraph Agent["Agent Core (M1)"]
      ORCH[Case Orchestrator<br/>LangGraph + checkpoints]
      SPEC[Read-only specialists<br/>booking·policy · supplier · travel conditions · finance · documents]
      AI[AI services<br/>ModelGateway · embeddings · intents · themes]
      EV[Evals]
    end
    subgraph Platform["Ops Platform (M2)"]
      CASES[cases · linkage · intents · timeline]
      RT[routing · sla · escalation]
      INS[insights · exports]
      PLT[iam · outbox/events · SSE · audit · jobs · idempotency]
    end
    subgraph Domain["Travel Domain (M3)"]
      TRV[booking system mock · policy engine · payments/refunds · flights · advisories · disruptions]
      TX[Transactions ledger<br/>quotes · consent · approvals · execute · verify]
      SUP[supply · side conversations · waivers · portal]
      KB[knowledge base (pgvector)]
      DOC[documents: extract · validate · corroborate]
    end
  end
  DB[(PostgreSQL 17 + pgvector · RLS)]
  FILES[(document store)]
  LLM[[Model providers]]
  A & O & S -->|REST + SSE| Backend
  ORCH --> SPEC --> TRV & SUP & KB & DOC & CASES
  ORCH -->|consented operations only| TX --> TRV
  Backend --> DB
  DOC --> FILES
  AI --> LLM
```

## 2. Key flows

- **Agency message → resolution:** Assistant → `/assist/sessions/{id}/messages` → orchestrator stages (understand, context, plan, investigate in parallel, documents, reason, verify claims, converse/consent, execute via ledger, verify outcome, follow-up/handoff) → tickets and timeline updated → SSE stream to the Assistant and the ops console.
- **External events resume work:** supplier waiver decisions, approvals and refund status changes arrive as outbox events and resume the waiting agent run from its checkpoint.
- **Human work:** ops agents use the same ledger (`OperationsPanel`) and see the agent's brief and trace inside the ticket workspace.

## 3. Cross-cutting design

| Concern | Design |
|---|---|
| Tenancy | principal-scoped repositories + Postgres RLS (`opsdesk_app` has no BYPASSRLS); agent tools run as the end user |
| Transactions | quote hash binds consent; approvals over threshold; idempotency keys; `submitted → confirmed → verified` |
| Events | transactional outbox, at-least-once delivery, idempotent subscribers, SSE fan-out |
| Errors | RFC 9457 problem+json with a fixed code registry |
| AI providers | `ModelGateway` (anthropic, OpenAI-compatible, scripted, replay); per-run ₹ budget; redaction before hosted calls |
| Observability | structlog JSON with trace IDs; agent steps with latency and cost; audit trail |
| Security | JWT; RBAC in API and tools; spotlighting of untrusted text; per-stage tool allowlists; no real PII |

## 4. Deployment

| Environment | Shape |
|---|---|
| Local | `make dev`: Postgres (Docker, pgvector), API with reload, Vite dev server |
| CI | GitHub Actions: backend, migrations, contracts, frontend, ownership, clean-room, security, e2e (Postgres service, scripted model) |
| Staging/demo | one container (API + built web) on a container host; managed Postgres with pgvector (Neon or Supabase); deployed by the Integration Owner from `stable-*` tags; `demo-reset` for a fresh world |

## 5. Scale path (documented, not built)

1. Split modules into services along existing boundaries (schemas and events already separate).
2. Outbox → message broker (Kafka/Redpanda) and CDC (Debezium) to the warehouse; webhooks for partners.
3. Agent workers scale horizontally (state in Postgres checkpoints); model routing by tier and cost.
4. Archive closed tickets after 18 months (exports read both); documents deleted 30 days after case closure; audit kept 7 years.
5. Replace mocks with TBO booking/hotel APIs, supplier channels and a commercial flight-status feed behind the same adapters.

## 6. Cost contrast (for the deck)

Per resolved case: OpsDesk model cost target ₹5–12 (measured by evals) versus per-resolution vendor prices of $0.99 (Fin) to $1.50–2.00 (Zendesk), i.e. roughly ₹87–176 at ₹88/USD. Infrastructure for the prototype: one small container plus a managed Postgres free/low tier.
