import { API_BASE_URL, toApiError } from '@/api/client'
import { getSession, setSession } from '@/api/session'
import type {
  AgentMessage,
  AgentRun,
  AgentRunDetail,
  AgentSession,
  AssistSessionView,
  BulkPlan,
  ConsentCondition,
  ConsentRequest,
  CopilotAction,
  EvalLatest,
  HandoffBrief,
  RunStarted,
} from './types'

async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const session = getSession()
  if (session) headers.set('Authorization', `Bearer ${session.access_token}`)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')

  const response = await globalThis.fetch(`${API_BASE_URL}/api/v1${path}`, { ...init, headers })
  if (!response.ok) {
    if (response.status === 401 && headers.has('Authorization')) setSession(null)
    throw await toApiError(response)
  }
  return (await response.json()) as T
}

export function listAssistSessions(): Promise<{ items: AgentSession[]; next_cursor: string | null }> {
  return requestJson('/assist/sessions')
}

export function createAssistSession(): Promise<AgentSession> {
  return requestJson('/assist/sessions', { method: 'POST' })
}

export function getAssistSession(sessionId: string): Promise<AssistSessionView> {
  return requestJson(`/assist/sessions/${encodeURIComponent(sessionId)}`)
}

export function sendAssistMessage(
  sessionId: string,
  content: string,
): Promise<{ message: AgentMessage; run_id: string }> {
  return requestJson(`/assist/sessions/${encodeURIComponent(sessionId)}/messages`, {
    method: 'POST',
    headers: { 'Idempotency-Key': crypto.randomUUID() },
    body: JSON.stringify({ content, attachment_document_ids: [] }),
  })
}

export function submitConsent(
  sessionId: string,
  payload: {
    consent_request_id: string
    quote_hash: string
    decision: 'approved' | 'declined'
    conditions?: ConsentCondition[]
  },
): Promise<ConsentRequest> {
  return requestJson(`/assist/sessions/${encodeURIComponent(sessionId)}/consent`, {
    method: 'POST',
    headers: { 'Idempotency-Key': crypto.randomUUID() },
    body: JSON.stringify(payload),
  })
}

export function listAgentRuns(params?: {
  ticketId?: string
  sessionId?: string
  status?: AgentRun['status']
}): Promise<{ items: AgentRun[]; next_cursor: string | null }> {
  const qs = new URLSearchParams()
  if (params?.ticketId) qs.set('ticket_id', params.ticketId)
  if (params?.sessionId) qs.set('session_id', params.sessionId)
  if (params?.status) qs.set('status', params.status)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return requestJson(`/agent/runs${suffix}`)
}

export function getAgentRun(runId: string): Promise<AgentRunDetail> {
  return requestJson(`/agent/runs/${encodeURIComponent(runId)}`)
}

export function getTicketBrief(ticketId: string): Promise<HandoffBrief> {
  return requestJson(`/agent/tickets/${encodeURIComponent(ticketId)}/brief`)
}

export function runTicketCopilot(ticketId: string, ask: CopilotAction): Promise<RunStarted> {
  return requestJson(`/agent/tickets/${encodeURIComponent(ticketId)}/copilot`, {
    method: 'POST',
    body: JSON.stringify({ ask }),
  })
}

export function getDisruptionPlan(disruptionId: string): Promise<BulkPlan> {
  return requestJson(`/agent/disruptions/${encodeURIComponent(disruptionId)}/plan`)
}

export function getLatestEvals(): Promise<EvalLatest> {
  return requestJson('/agent/evals/latest')
}
