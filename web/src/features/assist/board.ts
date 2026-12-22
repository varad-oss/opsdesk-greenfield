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

/** The stages in words an agency understands, for the progress stepper. */
export const STAGE_PLAIN: Record<Stage, string> = {
  understand: 'Reading your request',
  resolve_context: 'Finding your bookings',
  plan: 'Planning the checks',
  investigate: 'Checking bookings and suppliers',
  analyse_documents: 'Reading your documents',
  reason: 'Weighing the options',
  converse: 'Explaining the options',
  execute: 'Making the change',
  verify: 'Confirming the change',
  handoff: 'Passing to operations',
  done: 'Done',
}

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

export function formatOperationError(lastError: Record<string, unknown> | null | undefined): string | null {
  if (!lastError) return null
  const detail = lastError.detail ?? lastError.message ?? lastError.title ?? lastError.error ?? lastError.code
  if (typeof detail === 'string' && detail.trim()) return detail.trim()
  return 'The operation failed. Please review or retry with an operations specialist.'
}

export type ClarificationCandidate = {
  ref: string
  label: string
}

const BOOKING_REF_RE = /\bTBOH-\d{6}\b/g

/**
 * Extracts clickable booking-ref quick-reply candidates when the assistant is waiting
 * on a clarifying question (and not a pending consent card).
 */
export function extractClarificationCandidates(state: BoardState): ClarificationCandidate[] {
  const hasPendingConsent = state.consentRequests.some((c) => c.state === 'pending')
  const isWaitingForUser =
    state.waiting?.waiting_for === 'user' ||
    state.session?.status === 'waiting_user' ||
    state.issues.some((i) => i.status === 'awaiting_user')

  if (!isWaitingForUser || hasPendingConsent) return []

  const seen = new Set<string>()
  const out: ClarificationCandidate[] = []

  const add = (ref: string, label?: string) => {
    if (seen.has(ref)) return
    seen.add(ref)
    out.push({ ref, label: label && label.trim() ? label.trim() : ref })
  }

  for (const issue of state.issues) {
    if (issue.status !== 'awaiting_user') continue
    for (const amb of issue.ambiguities ?? []) {
      const matches = amb.match(BOOKING_REF_RE)
      if (matches) {
        for (const ref of matches) {
          add(ref, matches.length === 1 && amb !== ref ? amb : ref)
        }
      }
    }
  }

  if (out.length > 0) return out

  const lastAssistant = [...state.messages].reverse().find((m) => m.role === 'assistant')
  if (lastAssistant) {
    const matches = lastAssistant.content.match(BOOKING_REF_RE) ?? []
    for (const ref of matches) {
      add(ref)
    }
  }
  return out
}

export type IssueOutcome = {
  kind: 'cancelled_verified' | 'refund_status' | 'reconfirmed' | 'handed_off' | 'failed'
  label: string
  detail?: string
  ticketId?: string
  tone: Tone
}

export function operationsForIssue(state: BoardState, issue: CaseIssue): Operation[] {
  const consentOpIds = new Set(
    state.consentRequests.filter((c) => c.issue_id === issue.id).map((c) => c.operation_id),
  )
  const bookingRefs = new Set(issue.entities?.booking_refs ?? [])
  return state.operations.filter((op) => consentOpIds.has(op.id) || bookingRefs.has(op.booking_ref))
}

export function handoffForIssue(state: BoardState, issue: CaseIssue): HandoffBrief | undefined {
  if (issue.ticket_id) {
    const byTicket = state.handoffs.find((h) => h.ticket_id === issue.ticket_id)
    if (byTicket) return byTicket
  }
  if (issue.status === 'resolved') return undefined
  const bookingRefs = new Set(issue.entities?.booking_refs ?? [])
  if (bookingRefs.size > 0) {
    const byBooking = state.handoffs.find((h) => (h.bookings ?? []).some((ref) => bookingRefs.has(ref)))
    if (byBooking) return byBooking
  }
  if (issue.status === 'handed_off') {
    return state.handoffs.find((h) => h.intent === issue.intent_code)
  }
  return undefined
}

export function outcomeForIssue(state: BoardState, issue: CaseIssue): IssueOutcome | null {
  const ops = operationsForIssue(state, issue)
  const latestOp = ops[ops.length - 1]
  if (latestOp?.state === 'verified') {
    const refParts = [
      latestOp.external_ref ? `Supplier ref ${latestOp.external_ref}` : null,
      latestOp.refund_ref ? `Refund ${latestOp.refund_ref}` : null,
    ].filter(Boolean)
    const isCancel = latestOp.type === 'cancel_booking' || latestOp.type === 'cancel_item'
    return {
      kind: 'cancelled_verified',
      label: isCancel ? 'Cancelled and verified' : 'Completed and verified',
      detail: refParts.length > 0 ? refParts.join(' · ') : `Booking ${latestOp.booking_ref} verified.`,
      tone: 'ok',
    }
  }
  if (latestOp?.state === 'failed') {
    return {
      kind: 'failed',
      label: 'Operation failed',
      detail: formatOperationError(latestOp.last_error) ?? undefined,
      tone: 'danger',
    }
  }

  const brief = handoffForIssue(state, issue)
  if (issue.status === 'handed_off' || brief) {
    const ticketId = issue.ticket_id ?? brief?.ticket_id
    return {
      kind: 'handed_off',
      label: 'A ticket was raised for TBO operations',
      detail: brief?.current_state,
      ticketId: ticketId ?? undefined,
      tone: 'warn',
    }
  }

  const issueFindings = state.findings.filter((f) => f.issue_id === issue.id)
  if (issue.intent_code === 'reconfirmation' && issue.status === 'resolved') {
    const confRef =
      issue.entities?.references?.find((r) => /^HL-/i.test(r)) ??
      issueFindings
        .map((f) => (f.data?.hotel_confirmation_no ?? f.data?.hotel_confirmation) as string | undefined)
        .find((v) => typeof v === 'string' && v.length > 0)
    return {
      kind: 'reconfirmed',
      label: confRef ? `Reconfirmed · ${confRef}` : 'Reconfirmed',
      detail: issueFindings[0]?.claim,
      tone: 'ok',
    }
  }

  if (issue.intent_code === 'refund_status' && issue.status === 'resolved') {
    return {
      kind: 'refund_status',
      label: 'Refund status',
      detail: issueFindings[0]?.claim,
      tone: 'ok',
    }
  }

  return null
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

/**
 * Reconciles a freshly fetched `AssistSessionView` from the server with local stream state.
 * Server arrays replace stale local snapshots when non-empty (or always when `authoritative` is true,
 * e.g. after `run.completed`, `run.failed`, or SSE reconnect).
 */
export function hydrateBoardState(
  state: BoardState,
  view: AssistSessionView,
  authoritative = false,
): BoardState {
  const base = initialBoardState(view)
  if (state.session && state.session.id !== view.session.id) {
    return base
  }
  if (authoritative) {
    const isClosed = view.session.status === 'closed'
    return {
      ...state,
      session: view.session,
      messages: base.messages,
      issues: base.issues,
      findings: base.findings,
      options: base.options,
      consentRequests: base.consentRequests,
      operations: base.operations,
      handoffs: base.handoffs,
      activeRunId: isClosed ? null : state.activeRunId,
      waiting: isClosed || view.session.status === 'active' ? null : state.waiting,
    }
  }
  return {
    ...state,
    session: view.session,
    messages: base.messages.length >= state.messages.length ? base.messages : state.messages,
    issues: base.issues.length >= state.issues.length ? base.issues : state.issues,
    findings: base.findings.length >= state.findings.length ? base.findings : state.findings,
    options: base.options.length >= state.options.length ? base.options : state.options,
    consentRequests:
      base.consentRequests.length >= state.consentRequests.length ? base.consentRequests : state.consentRequests,
    operations: base.operations.length >= state.operations.length ? base.operations : state.operations,
    handoffs: base.handoffs.length >= state.handoffs.length ? base.handoffs : state.handoffs,
  }
}

function normalizeStep(step: Extract<AgentStreamEvent, { event?: 'step.completed' }>['data']): AgentStep {
  return {
    ...step,
    cost: step.cost ? normalizeMoney(step.cost) : step.cost,
  }
}

function normalizeOption(
  opt: Extract<AgentStreamEvent, { event?: 'options.presented' }>['data']['options'][number],
): ResolutionOption {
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
    case 'consent.requested': {
      // A decision made with the Approve or Decline button emits no stream event, so on reload the
      // replayed request is older than the decision already loaded. A decided consent never reopens.
      const next = normalizeConsent(event.data)
      const known = state.consentRequests.find((c) => c.id === next.id)
      if (known && known.state !== 'pending' && next.state === 'pending') return { ...state, appliedEventKeys }
      return { ...state, appliedEventKeys, consentRequests: upsertById(state.consentRequests, next) }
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
