import type { Tone } from '@/design'
import type {
  AgentMessage,
  AgentSession,
  AgentStep,
  AgentStreamEvent,
  AssistSessionView,
  CaseIssue,
  ConsentRequest,
  DocumentAnalysis,
  Finding,
  HandoffBrief,
  Money,
  Operation,
  OperationState,
  ResolutionOption,
  RunWaiting,
  SourceKind,
  Stage,
} from './types'

export const STAGES: Stage[] = [
  'understand',
  'resolve_context',
  'plan',
  'investigate',
  'analyse_documents',
  'reason',
  'converse',
  'execute',
  'verify',
  'handoff',
  'done',
]

export const STAGE_LABEL: Record<Stage, string> = {
  understand: 'Understand',
  resolve_context: 'Context',
  plan: 'Plan',
  investigate: 'Investigate',
  analyse_documents: 'Documents',
  reason: 'Reason',
  converse: 'Converse',
  execute: 'Execute',
  verify: 'Verify',
  handoff: 'Handoff',
  done: 'Done',
}

export const SOURCE_STYLE: Record<SourceKind, { tone: Tone; authorityLabel: string }> = {
  opsdesk_ledger: { tone: 'ok', authorityLabel: 'System of record' },
  booking_system: { tone: 'ok', authorityLabel: 'System of record' },
  supplier_system: { tone: 'accent', authorityLabel: 'Supplier' },
  flight_status: { tone: 'accent', authorityLabel: 'Live feed' },
  official_advisory: { tone: 'accent', authorityLabel: 'Official advisory' },
  policy_kb: { tone: 'accent', authorityLabel: 'Policy' },
  case_history: { tone: 'neutral', authorityLabel: 'Case history' },
  uploaded_document: { tone: 'neutral', authorityLabel: 'Document' },
  agency_statement: { tone: 'neutral', authorityLabel: 'Agency statement' },
  web: { tone: 'warn', authorityLabel: 'Web' },
}

export function normalizeMoney(money: { amount_minor: number; currency?: 'INR' }): Money {
  return { amount_minor: money.amount_minor, currency: money.currency ?? 'INR' }
}

export function operationStatusMeta(state: OperationState): { label: string; tone: Tone; completed: boolean } {
  switch (state) {
    case 'verified':
      return { label: 'Completed', tone: 'ok', completed: true }
    case 'submitted':
    case 'confirmed':
      return { label: 'In progress (not yet verified)', tone: 'accent', completed: false }
    case 'executing':
      return { label: 'Executing', tone: 'accent', completed: false }
    case 'awaiting_consent':
      return { label: 'Awaiting consent', tone: 'warn', completed: false }
    case 'consented':
      return { label: 'Consented', tone: 'accent', completed: false }
    case 'awaiting_approval':
      return { label: 'Awaiting approval', tone: 'warn', completed: false }
    case 'approved':
      return { label: 'Approved', tone: 'accent', completed: false }
    case 'failed':
      return { label: 'Failed', tone: 'danger', completed: false }
    case 'expired':
      return { label: 'Expired', tone: 'danger', completed: false }
    case 'withdrawn':
      return { label: 'Withdrawn', tone: 'neutral', completed: false }
    case 'compensating':
      return { label: 'Compensating', tone: 'warn', completed: false }
    case 'compensated':
      return { label: 'Compensated', tone: 'neutral', completed: false }
    case 'proposed':
    case 'quoted':
      return { label: 'Quoted', tone: 'neutral', completed: false }
  }
}

export type BoardState = {
  session: AgentSession | null
  messages: AgentMessage[]
  issues: CaseIssue[]
  steps: AgentStep[]
  findings: Finding[]
  options: ResolutionOption[]
  consentRequests: ConsentRequest[]
  operations: Operation[]
  documents: DocumentAnalysis[]
  handoffs: HandoffBrief[]
  activeRunId: string | null
  stage: Stage | null
  waiting: RunWaiting | null
  lastRunCost: Money | null
  lastRunStatus: string | null
  appliedEventKeys: string[]
}

function upsertById<T extends { id: string }>(items: T[], next: T): T[] {
  const idx = items.findIndex((item) => item.id === next.id)
  if (idx === -1) return [...items, next]
  const copy = items.slice()
  copy[idx] = next
  return copy
}

function eventDedupeKey(event: AgentStreamEvent, sseId?: string): string | null {
  if (sseId) return `sse:${sseId}`
  switch (event.event) {
    case 'run.started':
      return `run.started:${event.data.run_id}:${event.data.trigger}`
    case 'stage.changed':
      return `stage.changed:${event.data.run_id}:${event.data.stage}`
    case 'issue.identified':
      return `issue.identified:${event.data.id}:${event.data.status}`
    case 'step.completed':
      return `step.completed:${event.data.id}:${event.data.status}`
    case 'finding.added':
      return `finding.added:${event.data.id}`
    case 'document.analyzed':
      return `document.analyzed:${event.data.document_id}:${event.data.checks_passed}:${event.data.checks_failed}`
    case 'options.presented':
      return `options.presented:${event.data.issue_id}:${event.data.options.map((o) => o.id).join(',')}`
    case 'consent.requested':
      return `consent.requested:${event.data.id}:${event.data.state}:${event.data.quote_hash}`
    case 'operation.updated':
      return `operation.updated:${event.data.id}:${event.data.state}:${event.data.attempts ?? 0}`
    case 'assistant.message':
      return `assistant.message:${event.data.id}`
    case 'handoff.created':
      return `handoff.created:${event.data.id}`
    case 'run.waiting':
      return `run.waiting:${event.data.run_id}:${event.data.waiting_for}:${event.data.detail}`
    case 'run.completed':
      return `run.completed:${event.data.run_id}:${event.data.status}`
    case 'run.failed':
      return `run.failed:${event.data.run_id}:${event.data.status}`
    default:
      return null
  }
}

export function initialBoardState(view?: AssistSessionView | null): BoardState {
  if (!view) {
    return {
      session: null,
      messages: [],
      issues: [],
      steps: [],
      findings: [],
      options: [],
      consentRequests: [],
      operations: [],
      documents: [],
      handoffs: [],
      activeRunId: null,
      stage: null,
      waiting: null,
      lastRunCost: null,
      lastRunStatus: null,
      appliedEventKeys: [],
    }
  }
  return {
    session: view.session,
    messages: view.messages ?? [],
    issues: [...(view.issues ?? [])].sort((a, b) => a.ordinal - b.ordinal),
    steps: [],
    findings: view.findings ?? [],
    options: [...(view.options ?? [])].sort((a, b) => a.rank - b.rank),
    consentRequests: view.consent_requests ?? [],
    operations: view.operations ?? [],
    documents: [],
    handoffs: view.handoffs ?? [],
    activeRunId: null,
    stage: null,
    waiting: null,
    lastRunCost: null,
    lastRunStatus: null,
    appliedEventKeys: [],
  }
}

function normalizeStep(step: Extract<AgentStreamEvent, { event?: 'step.completed' }>['data']): AgentStep {
  return {
    ...step,
    cost: step.cost ? normalizeMoney(step.cost) : step.cost,
  }
}

function normalizeOption(opt: Extract<AgentStreamEvent, { event?: 'options.presented' }>['data']['options'][number]): ResolutionOption {
  return {
    ...opt,
    charge: opt.charge ? normalizeMoney(opt.charge) : opt.charge,
  }
}

function normalizeConsent(consent: Extract<AgentStreamEvent, { event?: 'consent.requested' }>['data']): ConsentRequest {
  return {
    ...consent,
    charge: normalizeMoney(consent.charge),
    conditions_offered: consent.conditions_offered?.map((c) => ({
      ...c,
      value:
        typeof c.value === 'object' && c.value !== null && 'amount_minor' in c.value
          ? normalizeMoney(c.value)
          : c.value,
    })),
  }
}

function normalizeOperation(op: Extract<AgentStreamEvent, { event?: 'operation.updated' }>['data']): Operation {
  return {
    ...op,
    attempts: op.attempts ?? 0,
    quote: {
      ...op.quote,
      breakdown: {
        ...op.quote.breakdown,
        charge: normalizeMoney(op.quote.breakdown.charge),
        refund: normalizeMoney(op.quote.breakdown.refund),
        fees: normalizeMoney(op.quote.breakdown.fees),
      },
    },
  }
}

function normalizeHandoff(brief: Extract<AgentStreamEvent, { event?: 'handoff.created' }>['data']): HandoffBrief {
  return {
    ...brief,
    calculations: brief.calculations?.map((c) => ({
      ...c,
      value:
        typeof c.value === 'object' && c.value !== null && 'amount_minor' in c.value
          ? normalizeMoney(c.value)
          : c.value,
    })),
  }
}

export function boardReducer(
  state: BoardState,
  event: AgentStreamEvent & { sse_id?: string },
): BoardState {
  const key = eventDedupeKey(event, event.sse_id)
  if (key && state.appliedEventKeys.includes(key)) {
    return state
  }
  const appliedEventKeys = key ? [...state.appliedEventKeys, key] : state.appliedEventKeys

  switch (event.event) {
    case 'run.started':
      return {
        ...state,
        appliedEventKeys,
        activeRunId: event.data.run_id,
        waiting: null,
        lastRunStatus: 'running',
      }
    case 'stage.changed':
      return {
        ...state,
        appliedEventKeys,
        stage: event.data.stage,
      }
    case 'issue.identified':
      return {
        ...state,
        appliedEventKeys,
        issues: upsertById(state.issues, event.data).sort((a, b) => a.ordinal - b.ordinal),
      }
    case 'step.completed':
      return {
        ...state,
        appliedEventKeys,
        steps: upsertById(state.steps, normalizeStep(event.data)),
      }
    case 'finding.added':
      return {
        ...state,
        appliedEventKeys,
        findings: upsertById(state.findings, event.data),
      }
    case 'document.analyzed': {
      const idx = state.documents.findIndex((d) => d.document_id === event.data.document_id)
      const documents =
        idx === -1
          ? [...state.documents, event.data]
          : state.documents.map((d, i) => (i === idx ? event.data : d))
      return { ...state, appliedEventKeys, documents }
    }
    case 'options.presented': {
      const otherOptions = state.options.filter((o) => o.issue_id !== event.data.issue_id)
      const sortedIncoming = event.data.options.map(normalizeOption).sort((a, b) => a.rank - b.rank)
      return {
        ...state,
        appliedEventKeys,
        options: [...otherOptions, ...sortedIncoming],
      }
    }
    case 'consent.requested':
      return {
        ...state,
        appliedEventKeys,
        consentRequests: upsertById(state.consentRequests, normalizeConsent(event.data)),
      }
    case 'operation.updated':
      return {
        ...state,
        appliedEventKeys,
        operations: upsertById(state.operations, normalizeOperation(event.data)),
      }
    case 'assistant.message':
      return {
        ...state,
        appliedEventKeys,
        messages: upsertById(state.messages, event.data),
      }
    case 'handoff.created':
      return {
        ...state,
        appliedEventKeys,
        handoffs: upsertById(state.handoffs, normalizeHandoff(event.data)),
      }
    case 'run.waiting':
      return {
        ...state,
        appliedEventKeys,
        waiting: event.data,
        activeRunId: null,
        lastRunStatus: `waiting_${event.data.waiting_for}`,
      }
    case 'run.completed':
      return {
        ...state,
        appliedEventKeys,
        activeRunId: null,
        waiting: null,
        stage: 'done',
        lastRunStatus: event.data.status,
        lastRunCost: normalizeMoney(event.data.cost),
      }
    case 'run.failed':
      return {
        ...state,
        appliedEventKeys,
        activeRunId: null,
        waiting: null,
        lastRunStatus: event.data.status,
        lastRunCost: normalizeMoney(event.data.cost),
      }
    default:
      return state
  }
}
