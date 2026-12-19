import { http, HttpResponse } from 'msw'
import type { AgentMessage, AgentSession, AssistSessionView, ConsentRequest } from '@/features/assist'
import {
  F1_CONSENT_REQUEST,
  F1_EVALS_LATEST,
  F1_FINDINGS,
  F1_HANDOFF_BRIEF,
  F1_INITIAL_VIEW,
  F1_ISSUES,
  F1_OPERATION,
  F1_OPTIONS,
  F1_RUN_DETAIL,
  F1_SESSION,
  F1_STREAM_EVENTS,
} from './f1'

const sessions = new Map<string, AssistSessionView>([[F1_SESSION.id, F1_INITIAL_VIEW]])
const consentStates = new Map<string, ConsentRequest>([[F1_CONSENT_REQUEST.id, F1_CONSENT_REQUEST]])

function problemJson(status: number, code: string, title: string, detail: string, instance: string) {
  return HttpResponse.json(
    {
      type: `https://opsdesk.example/problems/${code}`,
      title,
      status,
      detail,
      instance,
      code,
      trace_id: 'mock',
    },
    { status, headers: { 'Content-Type': 'application/problem+json' } },
  )
}

export const handlers = [
  http.post('*/api/v1/assist/sessions', () => {
    const id = `ses_${Date.now().toString(36)}`
    const session: AgentSession = {
      id,
      agency_id: 'agy_mns',
      user_id: 'usr_priya_mns',
      status: 'active',
      ticket_ids: [],
      created_at: new Date().toISOString(),
    }
    sessions.set(id, {
      session,
      messages: [],
      issues: [],
      findings: [],
      options: [],
      consent_requests: [],
      operations: [],
      documents: [],
      handoffs: [],
    })
    return HttpResponse.json(session, { status: 201 })
  }),

  http.get('*/api/v1/assist/sessions', () => {
    const items = Array.from(sessions.values()).map((view) => view.session)
    return HttpResponse.json({ items, next_cursor: null })
  }),

  http.get('*/api/v1/assist/sessions/:sessionId', ({ params }) => {
    const sessionId = String(params.sessionId)
    const view = sessions.get(sessionId)
    if (!view) {
      return problemJson(
        404,
        'not_found',
        'Not found',
        `Session ${sessionId} was not found.`,
        `/api/v1/assist/sessions/${sessionId}`,
      )
    }
    return HttpResponse.json(view)
  }),

  http.post('*/api/v1/assist/sessions/:sessionId/messages', async ({ params, request }) => {
    const sessionId = String(params.sessionId)
    if (!request.headers.get('Idempotency-Key')) {
      return problemJson(
        400,
        'missing_idempotency_key',
        'Idempotency-Key required',
        'The Idempotency-Key header is required when posting a message.',
        `/api/v1/assist/sessions/${sessionId}/messages`,
      )
    }
    const body = (await request.json()) as { content?: string; attachment_document_ids?: string[] }
    const runId = sessionId === F1_SESSION.id ? 'run_demo_f1' : `run_${Date.now().toString(36)}`
    const message: AgentMessage = {
      id: `msg_${Date.now().toString(36)}`,
      session_id: sessionId,
      role: 'user',
      content: body.content ?? '',
      attachment_document_ids: body.attachment_document_ids ?? [],
      created_at: new Date().toISOString(),
      run_id: runId,
    }
    const view = sessions.get(sessionId)
    if (view) {
      sessions.set(sessionId, { ...view, messages: [...(view.messages ?? []), message] })
    }
    return HttpResponse.json({ message, run_id: runId }, { status: 202 })
  }),

  http.get('*/api/v1/assist/sessions/:sessionId/stream', ({ request }) => {
    const encoder = new TextEncoder()
    const lastEventId = Number.parseInt(request.headers.get('Last-Event-ID') ?? '0', 10)
    const startIndex = Number.isFinite(lastEventId) && lastEventId > 0 ? lastEventId : 0

    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        let index = startIndex
        let timer: ReturnType<typeof setTimeout> | null = null

        const close = () => {
          if (timer !== null) clearTimeout(timer)
          try {
            controller.close()
          } catch {
            // Stream already closed.
          }
        }

        request.signal.addEventListener('abort', close)
        controller.enqueue(encoder.encode('retry: 3000\n\n'))

        const pushNext = () => {
          if (request.signal.aborted || index >= F1_STREAM_EVENTS.length) {
            close()
            return
          }
          const seq = index + 1
          const item = F1_STREAM_EVENTS[index++]
          const payload = `id: ${seq}\nevent: ${item.event}\ndata: ${JSON.stringify(item.data)}\n\n`
          controller.enqueue(encoder.encode(payload))
          if (index < F1_STREAM_EVENTS.length) {
            timer = setTimeout(pushNext, 300)
          } else {
            close()
          }
        }

        if (index < F1_STREAM_EVENTS.length) {
          timer = setTimeout(pushNext, 300)
        } else {
          close()
        }
      },
    })

    return new HttpResponse(stream, {
      status: 200,
      headers: {
        'Content-Type': 'text/event-stream',
        'Cache-Control': 'no-cache',
      },
    })
  }),

  http.post('*/api/v1/assist/sessions/:sessionId/consent', async ({ params, request }) => {
    const sessionId = String(params.sessionId)
    const instance = `/api/v1/assist/sessions/${sessionId}/consent`
    if (!request.headers.get('Idempotency-Key')) {
      return problemJson(
        400,
        'missing_idempotency_key',
        'Idempotency-Key required',
        'The Idempotency-Key header is required when recording consent.',
        instance,
      )
    }

    const body = (await request.json()) as {
      consent_request_id: string
      quote_hash: string
      decision: 'approved' | 'declined'
      conditions?: ConsentRequest['conditions_offered']
    }
    const existing = consentStates.get(body.consent_request_id) ?? {
      ...F1_CONSENT_REQUEST,
      id: body.consent_request_id,
      session_id: sessionId,
    }

    if (existing.state !== 'pending') {
      return problemJson(
        409,
        'invalid_transition',
        'Consent already decided',
        `Consent request ${existing.id} has already been ${existing.state}.`,
        instance,
      )
    }
    if (body.quote_hash !== existing.quote_hash) {
      return problemJson(
        409,
        'consent_mismatch',
        'Quote hash mismatch',
        'The quote has changed since this consent request was shown. Please review the updated quote.',
        instance,
      )
    }

    const updated: ConsentRequest = {
      ...existing,
      state: body.decision,
    }
    consentStates.set(updated.id, updated)
    const view = sessions.get(sessionId)
    if (view) {
      const nextConsents = (view.consent_requests ?? []).some((c) => c.id === updated.id)
        ? (view.consent_requests ?? []).map((c) => (c.id === updated.id ? updated : c))
        : [...(view.consent_requests ?? []), updated]
      const baseOps = (view.operations?.length ?? 0) > 0 ? (view.operations ?? []) : [F1_OPERATION]
      const nextOps =
        body.decision === 'approved'
          ? baseOps.map((op) =>
              op.id === updated.operation_id
                ? { ...op, state: 'verified' as const, external_ref: 'CXL-88412', refund_ref: 'RF-99104' }
                : op,
            )
          : baseOps
      sessions.set(sessionId, {
        ...view,
        session: { ...view.session, status: 'active' },
        issues: (view.issues?.length ?? 0) > 0 ? view.issues : F1_ISSUES,
        findings: (view.findings?.length ?? 0) > 0 ? view.findings : F1_FINDINGS,
        options: (view.options?.length ?? 0) > 0 ? view.options : F1_OPTIONS,
        handoffs: (view.handoffs?.length ?? 0) > 0 ? view.handoffs : [F1_HANDOFF_BRIEF],
        consent_requests: nextConsents,
        operations: nextOps,
      })
    }
    return HttpResponse.json(updated)
  }),

  http.get('*/api/v1/agent/runs', ({ request }) => {
    const url = new URL(request.url)
    const ticketId = url.searchParams.get('ticket_id')
    const sessionId = url.searchParams.get('session_id')
    const matchesTicket = !ticketId || ticketId === F1_HANDOFF_BRIEF.ticket_id
    const matchesSession = !sessionId || sessionId === F1_SESSION.id
    const items = matchesTicket && matchesSession ? [F1_RUN_DETAIL.run] : []
    return HttpResponse.json({ items, next_cursor: null })
  }),

  http.get('*/api/v1/agent/runs/:runId', ({ params }) => {
    const runId = String(params.runId)
    if (runId !== F1_RUN_DETAIL.run.id) {
      return problemJson(
        404,
        'not_found',
        'Not found',
        `Agent run ${runId} was not found.`,
        `/api/v1/agent/runs/${runId}`,
      )
    }
    return HttpResponse.json(F1_RUN_DETAIL)
  }),

  http.get('*/api/v1/agent/tickets/:ticketId/brief', ({ params }) => {
    const ticketId = String(params.ticketId)
    if (ticketId !== F1_HANDOFF_BRIEF.ticket_id) {
      return problemJson(
        404,
        'not_found',
        'Not found',
        `No agent brief for ticket ${ticketId}.`,
        `/api/v1/agent/tickets/${ticketId}/brief`,
      )
    }
    return HttpResponse.json(F1_HANDOFF_BRIEF)
  }),

  http.get('*/api/v1/agent/evals/latest', () => HttpResponse.json(F1_EVALS_LATEST)),
]
