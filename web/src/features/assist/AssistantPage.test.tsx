import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { MemoryRouter, Route, Routes } from 'react-router'
import { expect, test } from 'vitest'
import { F1_CONSENT_REQUEST, F1_ISSUES, F1_OPERATION, F1_SESSION } from '@/api/fixtures/agent/f1'
import { server } from '@/mocks/server'
import { AssistantPage } from './AssistantPage'
import type { AssistSessionView } from './types'

function renderPage(sessionId: string) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/agency/assist/${sessionId}`]}>
        <Routes>
          <Route path="/agency/assist/:sessionId" element={<AssistantPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function sseResponse(lines: string[]) {
  return new HttpResponse(`${lines.join('\n')}\n\n`, {
    status: 200,
    headers: { 'Content-Type': 'text/event-stream' },
  })
}

test('clarifying question shows candidate booking quick-reply buttons while keeping message box usable', async () => {
  const sentMessages: string[] = []
  const clarifyView: AssistSessionView = {
    session: { ...F1_SESSION, id: 'ses_clarify', status: 'waiting_user', ticket_ids: [] },
    messages: [
      {
        id: 'msg_u1',
        session_id: 'ses_clarify',
        role: 'user',
        content: 'Please cancel the Rao hotel booking',
        attachment_document_ids: [],
        created_at: '2026-12-18T09:00:00Z',
        run_id: 'run_c1',
      },
      {
        id: 'msg_a1',
        session_id: 'ses_clarify',
        role: 'assistant',
        content: 'Which booking did you mean: TBOH-418230 or TBOH-419901?',
        attachment_document_ids: [],
        created_at: '2026-12-18T09:00:05Z',
        run_id: 'run_c1',
      },
    ],
    issues: [
      {
        id: 'iss_c1',
        session_id: 'ses_clarify',
        ordinal: 1,
        summary: 'Cancel Rao hotel booking',
        intent_code: 'cancellation',
        explicit_request: 'cancel_booking',
        entities: { booking_refs: [], traveller_names: ['Rao'] },
        missing: [],
        ambiguities: ['TBOH-418230', 'TBOH-419901'],
        ticket_id: null,
        status: 'awaiting_user',
      },
    ],
    findings: [],
    options: [],
    consent_requests: [],
    operations: [],
    documents: [],
    handoffs: [],
  }

  server.use(
    http.get('*/api/v1/assist/sessions/ses_clarify', () => HttpResponse.json(clarifyView)),
    http.get('*/api/v1/assist/sessions/ses_clarify/stream', () => sseResponse([': keep-alive'])),
    http.post('*/api/v1/assist/sessions/ses_clarify/messages', async ({ request }) => {
      const body = (await request.json()) as { content: string }
      sentMessages.push(body.content)
      return HttpResponse.json(
        {
          message: {
            id: 'msg_u2',
            session_id: 'ses_clarify',
            role: 'user',
            content: body.content,
            attachment_document_ids: [],
            created_at: '2026-12-18T09:01:00Z',
            run_id: 'run_c2',
          },
          run_id: 'run_c2',
        },
        { status: 202 },
      )
    }),
  )

  const user = userEvent.setup()
  renderPage('ses_clarify')

  expect((await screen.findAllByText('Waiting for you')).length).toBeGreaterThan(0)
  const messageBox = screen.getByLabelText('Message')
  expect(messageBox).toBeEnabled()

  // Live region for conversation transcript is present.
  expect(screen.getByRole('log', { name: 'Conversation transcript' })).toHaveAttribute('aria-live', 'polite')

  const quickGroup = screen.getByRole('group', { name: 'Choose a booking' })
  expect(quickGroup).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'TBOH-418230' }))

  await waitFor(() => {
    expect(sentMessages).toEqual(['TBOH-418230'])
  })
})

test('run.failed shows Retry button that resends last message with a new Idempotency-Key and refetches session', async () => {
  let getCount = 0
  const idempotencyKeys: string[] = []
  const resentPayloads: string[] = []

  const baseView: AssistSessionView = {
    session: { ...F1_SESSION, id: 'ses_fail', status: 'active', ticket_ids: [] },
    messages: [
      {
        id: 'msg_f_u1',
        session_id: 'ses_fail',
        role: 'user',
        content: 'Check TBOH-421664 reconfirmation',
        attachment_document_ids: [],
        created_at: '2026-12-18T09:00:00Z',
        run_id: 'run_fail_1',
      },
    ],
    issues: [],
    findings: [],
    options: [],
    consent_requests: [],
    operations: [],
    documents: [],
    handoffs: [],
  }

  server.use(
    http.get('*/api/v1/assist/sessions/ses_fail', () => {
      getCount += 1
      return HttpResponse.json(baseView)
    }),
    http.get('*/api/v1/assist/sessions/ses_fail/stream', () =>
      sseResponse([
        'id: 1',
        'event: run.failed',
        `data: ${JSON.stringify({ run_id: 'run_fail_1', status: 'failed', cost: { amount_minor: 0, currency: 'INR' } })}`,
      ]),
    ),
    http.post('*/api/v1/assist/sessions/ses_fail/messages', async ({ request }) => {
      const key = request.headers.get('Idempotency-Key')
      if (key) idempotencyKeys.push(key)
      const body = (await request.json()) as { content: string }
      resentPayloads.push(body.content)
      return HttpResponse.json(
        {
          message: {
            id: `msg_retry_${idempotencyKeys.length}`,
            session_id: 'ses_fail',
            role: 'user',
            content: body.content,
            attachment_document_ids: [],
            created_at: '2026-12-18T09:02:00Z',
            run_id: `run_retry_${idempotencyKeys.length}`,
          },
          run_id: `run_retry_${idempotencyKeys.length}`,
        },
        { status: 202 },
      )
    }),
  )

  const user = userEvent.setup()
  renderPage('ses_fail')

  // Alert with Retry button appears after run.failed, and session was refetched.
  expect(await screen.findByRole('button', { name: /Retry/ })).toBeInTheDocument()
  await waitFor(() => {
    expect(getCount).toBeGreaterThanOrEqual(2)
  })

  await user.click(screen.getByRole('button', { name: /Retry/ }))
  await waitFor(() => {
    expect(resentPayloads).toEqual(['Check TBOH-421664 reconfirmation'])
  })
  expect(idempotencyKeys).toHaveLength(1)
  expect(idempotencyKeys[0].length).toBeGreaterThan(8)
})

test('dedupes replayed SSE events by stream id and refetches on run.completed', async () => {
  let getCount = 0
  const baseView: AssistSessionView = {
    session: { ...F1_SESSION, id: 'ses_dedupe', status: 'active', ticket_ids: [] },
    messages: [],
    issues: [],
    findings: [],
    options: [],
    consent_requests: [],
    operations: [],
    documents: [],
    handoffs: [],
  }

  server.use(
    http.get('*/api/v1/assist/sessions/ses_dedupe', () => {
      getCount += 1
      return HttpResponse.json(
        getCount === 1
          ? baseView
          : {
              ...baseView,
              messages: [
                {
                  id: 'msg_a_dedupe',
                  session_id: 'ses_dedupe',
                  role: 'assistant',
                  content: 'Booking TBOH-421664 is confirmed with HL-55102.',
                  attachment_document_ids: [],
                  created_at: '2026-12-18T09:05:00Z',
                  run_id: 'run_d1',
                },
              ],
            },
      )
    }),
    http.get('*/api/v1/assist/sessions/ses_dedupe/stream', () =>
      sseResponse([
        'id: 42',
        'event: assistant.message',
        `data: ${JSON.stringify({
          id: 'msg_a_dedupe',
          session_id: 'ses_dedupe',
          role: 'assistant',
          content: 'Booking TBOH-421664 is confirmed with HL-55102.',
          attachment_document_ids: [],
          created_at: '2026-12-18T09:05:00Z',
          run_id: 'run_d1',
        })}`,
        '',
        // Replayed with the exact same SSE id 42 (must be ignored even if id/text differs).
        'id: 42',
        'event: assistant.message',
        `data: ${JSON.stringify({
          id: 'msg_a_duplicate_should_be_ignored',
          session_id: 'ses_dedupe',
          role: 'assistant',
          content: 'Duplicate replay text that must not appear.',
          attachment_document_ids: [],
          created_at: '2026-12-18T09:05:01Z',
          run_id: 'run_d1',
        })}`,
        '',
        'id: 43',
        'event: run.completed',
        `data: ${JSON.stringify({ run_id: 'run_d1', status: 'completed', cost: { amount_minor: 0, currency: 'INR' } })}`,
      ]),
    ),
  )

  renderPage('ses_dedupe')

  await waitFor(() => {
    expect(getCount).toBeGreaterThanOrEqual(2)
  })
  expect(screen.getAllByText('Booking TBOH-421664 is confirmed with HL-55102.').length).toBeGreaterThanOrEqual(1)
  expect(screen.queryByText('Duplicate replay text that must not appear.')).not.toBeInTheDocument()
})

test('refetches session and sends Last-Event-ID when SSE stream reconnects', async () => {
  let getCount = 0
  let streamCalls = 0
  const lastEventIds: (string | null)[] = []

  const baseView: AssistSessionView = {
    session: { ...F1_SESSION, id: 'ses_reconn', status: 'active', ticket_ids: [] },
    messages: [],
    issues: [],
    findings: [],
    options: [],
    consent_requests: [],
    operations: [],
    documents: [],
    handoffs: [],
  }

  server.use(
    http.get('*/api/v1/assist/sessions/ses_reconn', () => {
      getCount += 1
      return HttpResponse.json(baseView)
    }),
    http.get('*/api/v1/assist/sessions/ses_reconn/stream', ({ request }) => {
      streamCalls += 1
      lastEventIds.push(request.headers.get('Last-Event-ID'))
      if (streamCalls === 1) {
        return sseResponse([
          'retry: 20',
          'id: 7',
          'event: stage.changed',
          `data: ${JSON.stringify({ run_id: 'run_r1', stage: 'investigate' })}`,
        ])
      }
      return sseResponse([': keep-alive'])
    }),
  )

  renderPage('ses_reconn')

  await waitFor(() => {
    expect(streamCalls).toBeGreaterThanOrEqual(2)
    expect(getCount).toBeGreaterThanOrEqual(2)
  })
  expect(lastEventIds[0]).toBeNull()
  expect(lastEventIds[1]).toBe('7')
})

test('after a reload, an approved change stays approved although the stream replays the request', async () => {
  // The server's current state: the agency approved by button, the change ran and was verified.
  const view: AssistSessionView = {
    session: { ...F1_SESSION, id: 'ses_done', status: 'active', ticket_ids: [] },
    messages: [],
    issues: [{ ...F1_ISSUES[0], session_id: 'ses_done', status: 'resolved' }],
    findings: [],
    options: [],
    consent_requests: [{ ...F1_CONSENT_REQUEST, state: 'approved' }],
    operations: [{ ...F1_OPERATION, state: 'verified' }],
    documents: [],
    handoffs: [],
  }
  const event = (id: number, name: string, data: unknown) => [`id: ${id}`, `event: ${name}`, `data: ${JSON.stringify(data)}`, '']
  let viewReads = 0
  server.use(
    http.get('*/api/v1/assist/sessions/ses_done', () => {
      viewReads += 1
      return HttpResponse.json(view)
    }),
    // A fresh connection replays the whole history, older than the view above.
    http.get('*/api/v1/assist/sessions/ses_done/stream', () =>
      sseResponse([
        ...event(1, 'issue.identified', { ...F1_ISSUES[0], session_id: 'ses_done', status: 'awaiting_user' }),
        ...event(2, 'consent.requested', F1_CONSENT_REQUEST),
        ...event(3, 'run.waiting', { run_id: 'run_demo_f1', waiting_for: 'user', detail: 'consent' }),
        ...event(4, 'operation.updated', { ...F1_OPERATION, state: 'verified' }),
        ...event(5, 'run.completed', { run_id: 'run_demo_f1', status: 'completed', cost: { amount_minor: 0, currency: 'INR' } }),
      ]),
    ),
  )

  renderPage('ses_done')

  // The replayed run.completed asks for the session again; wait until that answer has been applied.
  await waitFor(() => expect(viewReads).toBeGreaterThanOrEqual(2))
  expect((await screen.findAllByText('Resolved')).length).toBeGreaterThan(0)
  expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument()
  expect(screen.queryByText('Waiting for you')).not.toBeInTheDocument()
})
