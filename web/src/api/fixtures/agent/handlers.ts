import { http, HttpResponse } from 'msw'
import type {
  AgentMessage,
  AgentRunDetail,
  AgentSession,
  AssistSessionView,
  BulkPlan,
  ConsentRequest,
  CopilotAction,
  HandoffBrief,
} from '@/features/assist'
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
const copilotRuns = new Map<string, AgentRunDetail>()
const ticketBriefs = new Map<string, HandoffBrief>([[F1_HANDOFF_BRIEF.ticket_id, F1_HANDOFF_BRIEF]])
let copilotSeq = 0

function buildCopilotRun(ticketId: string, ask: CopilotAction): AgentRunDetail {
  copilotSeq += 1
  const at = new Date().toISOString()
  const runId = `run_copilot_${ask}_${copilotSeq}`
  const issueId = `iss_copilot_${copilotSeq}`
  const bookingSrc = {
    kind: 'booking_system' as const,
    ref: 'TBOH-415907',
    label: 'Booking TBOH-415907',
    as_of: at,
  }
  const ticketSrc = {
    kind: 'case_history' as const,
    ref: ticketId,
    label: `Ticket ${ticketId}`,
    as_of: at,
  }

  let data: Record<string, unknown>
  let claim: string
  let options: AgentRunDetail['options'] = []

  if (ask === 'summarize') {
    claim = `OD-10988 (pending, p3 priority, Refund status): Kapoor refund has not arrived. Booking: TBOH-415907.`
    data = {
      ask,
      title: 'Case summary',
      content: claim,
      bullets: [
        'Booking TBOH-415907 is cancelled.',
        'Refund RF-77120 is processing for ₹42,750.00.',
      ],
    }
  } else if (ask === 'next_best_action') {
    claim = 'Next best actions: 1. Share verified refund status for RF-77120 and chase finance if past SLA.'
    data = {
      ask,
      title: 'Next best action',
      content: claim,
      actions: [
        'Share verified refund status for RF-77120 (processing, ₹42,750.00).',
        'Follow up with finance if settlement has not cleared within 24 hours.',
      ],
    }
    options = [
      {
        id: `rop_copilot_${copilotSeq}`,
        issue_id: issueId,
        kind: 'refund_chase',
        title: 'Chase refund RF-77120 (processing)',
        explanation: 'Confirm settlement ETA and update the agency.',
        charge: { amount_minor: 0, currency: 'INR' },
        is_requested_action: true,
        is_retention_offer: false,
        recommended: true,
        rank: 1,
      },
    ]
  } else if (ask === 'draft_reply') {
    claim = 'Hi team,\n\nRefund RF-77120 for booking TBOH-415907 (₹42,750.00) is currently processing. We will share settlement confirmation shortly.\n\nBest regards,\nOpsDesk Support'
    data = {
      ask,
      title: 'Draft reply',
      content: claim,
      draft: claim,
    }
  } else {
    const briefId = `hof_copilot_${copilotSeq}`
    const brief: HandoffBrief = {
      ...F1_HANDOFF_BRIEF,
      id: briefId,
      ticket_id: ticketId,
      current_state: 'Copilot investigation verified refund RF-77120 is processing.',
      created_at: at,
    }
    ticketBriefs.set(ticketId, brief)
    claim = `Investigation complete (2 findings, brief ${briefId}): OD-10988 refund RF-77120 is processing.`
    data = {
      ask,
      title: 'Investigation complete',
      content: claim,
      bullets: ['Booking TBOH-415907 is cancelled.', 'Refund RF-77120 is processing for ₹42,750.00.'],
      actions: ['Chase finance for settlement confirmation on RF-77120.'],
      brief_id: briefId,
    }
    options = [
      {
        id: `rop_copilot_${copilotSeq}`,
        issue_id: issueId,
        kind: 'refund_chase',
        title: 'Chase refund RF-77120 (processing)',
        explanation: 'Confirm settlement ETA and update the agency.',
        is_requested_action: true,
        is_retention_offer: false,
        recommended: true,
        rank: 1,
      },
    ]
  }

  return {
    run: {
      id: runId,
      ticket_id: ticketId,
      trigger: 'copilot',
      status: 'completed',
      stage: 'done',
      started_at: at,
      ended_at: at,
      tokens_in: 0,
      tokens_out: 0,
      model_calls: 0,
      cost: { amount_minor: 0, currency: 'INR' },
    },
    steps: [
      {
        id: `stp_copilot_read_${copilotSeq}`,
        run_id: runId,
        stage: 'resolve_context',
        kind: 'tool',
        name: 'cases.get_ticket',
        summary: `Loaded ticket ${ticketId}`,
        status: 'ok',
        latency_ms: 12,
        sources: [ticketSrc],
        at,
      },
      {
        id: `stp_copilot_done_${copilotSeq}`,
        run_id: runId,
        stage: 'done',
        kind: 'decision',
        name: `copilot.${ask}`,
        summary: claim,
        status: 'ok',
        latency_ms: 24,
        sources: [ticketSrc, bookingSrc],
        at,
      },
    ],
    findings: [
      {
        id: `fnd_copilot_primary_${copilotSeq}`,
        issue_id: issueId,
        claim,
        data,
        source: ticketSrc,
        authority_rank: 6,
        confidence: 0.9,
      },
      {
        id: `fnd_copilot_booking_${copilotSeq}`,
        issue_id: issueId,
        claim: 'Booking TBOH-415907 is cancelled.',
        data: { booking_ref: 'TBOH-415907', status: 'cancelled' },
        source: bookingSrc,
        authority_rank: 1,
        confidence: 1.0,
      },
    ],
    options,
  }
}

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
    const base = matchesTicket && matchesSession ? [F1_RUN_DETAIL.run] : []
    const extra = Array.from(copilotRuns.values())
      .map((detail) => detail.run)
      .filter((run) => (!ticketId || run.ticket_id === ticketId) && !sessionId)
      .reverse()
    return HttpResponse.json({ items: [...extra, ...base], next_cursor: null })
  }),

  http.get('*/api/v1/agent/runs/:runId', ({ params }) => {
    const runId = String(params.runId)
    const copilotDetail = copilotRuns.get(runId)
    if (copilotDetail) {
      return HttpResponse.json(copilotDetail)
    }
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

  http.post('*/api/v1/agent/tickets/:ticketId/copilot', async ({ params, request }) => {
    const ticketId = String(params.ticketId)
    if (ticketId === 'tkt_does_not_exist') {
      return problemJson(
        404,
        'not_found',
        'Not found',
        `Ticket ${ticketId} was not found.`,
        `/api/v1/agent/tickets/${ticketId}/copilot`,
      )
    }
    const body = (await request.json()) as { ask: CopilotAction }
    const detail = buildCopilotRun(ticketId, body.ask)
    copilotRuns.set(detail.run.id, detail)
    return HttpResponse.json({ run_id: detail.run.id })
  }),

  http.get('*/api/v1/agent/tickets/:ticketId/brief', ({ params }) => {
    const ticketId = String(params.ticketId)
    const brief = ticketBriefs.get(ticketId)
    if (!brief) {
      return problemJson(
        404,
        'not_found',
        'Not found',
        `No agent brief for ticket ${ticketId}.`,
        `/api/v1/agent/tickets/${ticketId}/brief`,
      )
    }
    return HttpResponse.json(brief)
  }),

  http.get('*/api/v1/agent/disruptions/:disruptionId/plan', ({ params }) => {
    const disruptionId = String(params.disruptionId)
    if (disruptionId === 'dsr_does_not_exist' || disruptionId === 'dsr_unknown') {
      return problemJson(
        404,
        'not_found',
        'Not found',
        `Disruption ${disruptionId} was not found.`,
        `/api/v1/agent/disruptions/${disruptionId}/plan`,
      )
    }
    if (disruptionId === 'dsr_server_error') {
      return problemJson(
        503,
        'upstream_unavailable',
        'Upstream unavailable',
        'Could not reach the travel disruption service.',
        `/api/v1/agent/disruptions/${disruptionId}/plan`,
      )
    }
    const plan: BulkPlan = {
      id: 'bpl_demo_dxb',
      disruption_id: disruptionId,
      state: 'draft',
      created_at: new Date().toISOString(),
      items: [
        {
          booking_ref: 'TBOH-418230',
          agency_id: 'agy_mns',
          issue: 'Flight SI 421 cancelled; check-in in 2 days at Azure Creek Hotel',
          quote_id: 'qte_dxb_418230',
          recommended_option: {
            id: 'rop_dxb_418230',
            issue_id: 'iss_dxb_418230',
            kind: 'waiver_then_cancel',
            title: 'Request a force-majeure waiver, then cancel',
            explanation:
              'Travel affected by Dubai airspace restriction. Current cancellation quote is ₹18,400.00 (1 night); request a supplier force-majeure waiver before cancelling.',
            quote_id: 'qte_dxb_418230',
            charge: { amount_minor: 1_840_000, currency: 'INR' },
            is_requested_action: false,
            is_retention_offer: false,
            recommended: true,
            rank: 1,
            constraints: ['Requires supplier waiver approval to reduce cancellation charge to ₹0.00'],
          },
          outreach_draft:
            'Your travellers\' flight SI 421 for booking TBOH-418230 (Azure Creek Hotel in Dubai) is cancelled. The standard cancellation charge is currently ₹18,400.00; we can request a force-majeure charge waiver from the hotel before cancelling. Alternatively, we can move check-in at the same rate. Please reply with how you would like to proceed.',
        },
        {
          booking_ref: 'TBOH-500101',
          agency_id: 'agy_bnr',
          issue: 'Airspace closure affecting DXB; check-in in 5 days at Palm Breeze Suites',
          quote_id: 'qte_dxb_500101',
          recommended_option: {
            id: 'rop_dxb_500101',
            issue_id: 'iss_dxb_500101',
            kind: 'cancel',
            title: 'Free cancellation under current policy',
            explanation:
              'Current cancellation tier (free) carries ₹0.00 penalty; booking TBOH-500101 can be cancelled without a waiver.',
            quote_id: 'qte_dxb_500101',
            charge: { amount_minor: 0, currency: 'INR' },
            is_requested_action: false,
            is_retention_offer: false,
            recommended: true,
            rank: 1,
          },
          outreach_draft:
            'A travel disruption (airspace closure) is affecting booking TBOH-500101 (Palm Breeze Suites in Dubai). Cancellation is currently free (₹0.00) under the active policy. Please reply with how you would like to proceed.',
        },
      ],
    }
    return HttpResponse.json(plan)
  }),

  http.get('*/api/v1/agent/evals/latest', () => HttpResponse.json(F1_EVALS_LATEST)),
]
