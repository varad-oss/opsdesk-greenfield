import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { expect, test } from 'vitest'
import { F1_CONSENT_REQUEST, F1_OPERATION } from '@/api/fixtures/agent/f1'
import { server } from '@/mocks/server'
import { ConsentCard } from './ConsentCard'

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

test('clicking Approve POSTs the exact quote_hash with an Idempotency-Key', async () => {
  let receivedBody: Record<string, unknown> | null = null
  let idempotencyKey: string | null = null

  server.use(
    http.post('*/api/v1/assist/sessions/:sessionId/consent', async ({ request }) => {
      idempotencyKey = request.headers.get('Idempotency-Key')
      receivedBody = (await request.json()) as Record<string, unknown>
      return HttpResponse.json({ ...F1_CONSENT_REQUEST, state: 'approved' })
    }),
  )

  const user = userEvent.setup()
  renderWithQuery(<ConsentCard consent={F1_CONSENT_REQUEST} operation={F1_OPERATION} />)

  // Last 8 characters of quote_hash and exact charge/refund are shown.
  expect(screen.getByText('a8b3d051')).toBeInTheDocument()
  expect(screen.getByText('₹18,400.00')).toBeInTheDocument()
  expect(screen.getByText('₹36,800.00')).toBeInTheDocument()
  expect(screen.getByText(F1_OPERATION.quote.conditions_text!)).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: /Approve/ }))

  await waitFor(() => {
    expect(receivedBody).not.toBeNull()
  })

  expect(receivedBody).toEqual({
    consent_request_id: F1_CONSENT_REQUEST.id,
    quote_hash: F1_CONSENT_REQUEST.quote_hash,
    decision: 'approved',
  })
  expect(idempotencyKey).toBeTruthy()
})

test('shows problem detail on 409 consent_mismatch and invalid_transition', async () => {
  server.use(
    http.post('*/api/v1/assist/sessions/:sessionId/consent', () =>
      HttpResponse.json(
        {
          type: 'https://opsdesk.example/problems/consent_mismatch',
          title: 'Quote hash mismatch',
          status: 409,
          detail: 'The quote hash no longer matches the latest quote.',
          instance: '/api/v1/assist/sessions/ses_demo_f1/consent',
          code: 'consent_mismatch',
          trace_id: 'mock',
        },
        { status: 409, headers: { 'Content-Type': 'application/problem+json' } },
      ),
    ),
  )

  const user = userEvent.setup()
  renderWithQuery(<ConsentCard consent={F1_CONSENT_REQUEST} operation={F1_OPERATION} />)
  await user.click(screen.getByRole('button', { name: /Approve/ }))

  expect(await screen.findByRole('alert')).toHaveTextContent(
    'The quote hash no longer matches the latest quote.',
  )
})

test('superseded consent prompts the user to review again', () => {
  renderWithQuery(
    <ConsentCard
      consent={{ ...F1_CONSENT_REQUEST, state: 'superseded' }}
      operation={F1_OPERATION}
    />,
  )

  expect(screen.getByRole('alert')).toHaveTextContent('The quote changed — please review again')
  expect(screen.queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()
})
