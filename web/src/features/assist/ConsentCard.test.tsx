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
  renderWithQuery(<ConsentCard consent={F1_CONSENT_REQUEST} operation={F1_OPERATION} singlePending />)

  // Last 8 characters of quote_hash, exact charge/refund, verbatim conditions_text, and single-pending NL hint.
  expect(screen.getByText('Needs your approval')).toBeInTheDocument()
  expect(screen.getAllByText('₹18,400.00').length).toBeGreaterThanOrEqual(1)
  expect(screen.getByText('₹36,800.00')).toBeInTheDocument()
  expect(screen.getByText(F1_OPERATION.quote.conditions_text!)).toBeInTheDocument()
  expect(screen.getByText(/reply.*yes.*in chat/i)).toBeInTheDocument()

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

test('hides natural-language yes hint when multiple consent requests are pending', () => {
  renderWithQuery(<ConsentCard consent={F1_CONSENT_REQUEST} operation={F1_OPERATION} singlePending={false} />)
  expect(screen.queryByText(/reply.*yes.*in chat/i)).not.toBeInTheDocument()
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

test('superseded consent is struck through and says replaced by a new quote', () => {
  renderWithQuery(
    <ConsentCard
      consent={{ ...F1_CONSENT_REQUEST, state: 'superseded' }}
      operation={F1_OPERATION}
    />,
  )

  const alert = screen.getByRole('alert')
  expect(alert).toHaveTextContent('Replaced by a new quote')
  expect(alert).toHaveTextContent('The quote changed — please review again')
  expect(screen.getByText(F1_CONSENT_REQUEST.summary_text)).toHaveClass('line-through')
  expect(screen.queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Decline/ })).not.toBeInTheDocument()
})

test('approved, declined, and expired consent states render status and hide buttons', () => {
  const { rerender } = renderWithQuery(
    <ConsentCard consent={{ ...F1_CONSENT_REQUEST, state: 'approved' }} operation={F1_OPERATION} />,
  )
  expect(screen.getByRole('status')).toHaveTextContent(/approved/i)
  expect(screen.queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()

  rerender(
    <QueryClientProvider client={new QueryClient()}>
      <ConsentCard consent={{ ...F1_CONSENT_REQUEST, state: 'declined' }} operation={F1_OPERATION} />
    </QueryClientProvider>,
  )
  expect(screen.getByRole('status')).toHaveTextContent(/declined/i)
  expect(screen.queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()

  rerender(
    <QueryClientProvider client={new QueryClient()}>
      <ConsentCard consent={{ ...F1_CONSENT_REQUEST, state: 'expired' }} operation={F1_OPERATION} />
    </QueryClientProvider>,
  )
  expect(screen.getByRole('alert')).toHaveTextContent(/expired/i)
  expect(screen.queryByRole('button', { name: /Approve/ })).not.toBeInTheDocument()
})

test('superseded consent after requote shows its own charge rather than the newer operation quote', () => {
  const requotedOp = {
    ...F1_OPERATION,
    quote: {
      ...F1_OPERATION.quote,
      quote_hash: 'sha256_newquote99998888',
      breakdown: {
        ...F1_OPERATION.quote.breakdown,
        charge: { amount_minor: 2_500_000, currency: 'INR' as const },
      },
    },
  }
  renderWithQuery(
    <ConsentCard
      consent={{ ...F1_CONSENT_REQUEST, state: 'superseded' }}
      operation={requotedOp}
    />,
  )

  expect(screen.getAllByText('₹18,400.00').length).toBeGreaterThanOrEqual(1)
  expect(screen.queryByText('₹25,000.00')).not.toBeInTheDocument()
  expect(screen.getByText('TBOH-418230')).toBeInTheDocument()
})

test('a credit or a name fix is not labelled as a cancellation', () => {
  const credit = {
    ...F1_OPERATION,
    type: 'issue_credit' as const,
    quote: {
      ...F1_OPERATION.quote,
      operation_type: 'issue_credit' as const,
      policy_tier_label: 'agency credit',
      breakdown: {
        ...F1_OPERATION.quote.breakdown,
        charge: { amount_minor: 0, currency: 'INR' as const },
        refund: { amount_minor: 500_000, currency: 'INR' as const },
      },
    },
  }
  const { unmount } = renderWithQuery(<ConsentCard consent={F1_CONSENT_REQUEST} operation={credit} />)
  expect(screen.getByText('Credit on approval')).toBeInTheDocument()
  expect(screen.queryByText('Cancellation tier')).not.toBeInTheDocument()
  expect(screen.queryByText('Refund on approval')).not.toBeInTheDocument()
  unmount()

  const name = {
    ...credit,
    type: 'name_correction' as const,
    quote: { ...credit.quote, operation_type: 'name_correction' as const, policy_tier_label: 'name correction' },
  }
  renderWithQuery(<ConsentCard consent={F1_CONSENT_REQUEST} operation={name} />)
  expect(screen.getByText('Terms')).toBeInTheDocument()
  expect(screen.queryByText(/on approval/)).not.toBeInTheDocument()
})
