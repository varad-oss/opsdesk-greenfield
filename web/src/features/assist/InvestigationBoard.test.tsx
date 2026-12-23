import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { expect, test } from 'vitest'
import {
  F1_CONSENT_REQUEST,
  F1_OPERATION,
  F1_STREAM_EVENTS,
} from '@/api/fixtures/agent/f1'
import { boardReducer, initialBoardState } from './board'
import { InvestigationBoard } from './InvestigationBoard'

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(
    <MemoryRouter>
      <QueryClientProvider client={client}>{ui}</QueryClientProvider>
    </MemoryRouter>,
  )
}

test('groups F1 issues in ordinal order with findings, options, requested badge, and per-issue outcomes', () => {
  const state = F1_STREAM_EVENTS.reduce((acc, ev) => boardReducer(acc, ev), initialBoardState())
  const { container } = renderWithQuery(
    <InvestigationBoard state={state} onConsentUpdated={() => {}} />,
  )

  const issueCards = Array.from(container.querySelectorAll('[data-issue-ordinal]'))
  expect(issueCards.map((el) => el.getAttribute('data-issue-ordinal'))).toEqual(['1', '2', '3'])

  // Issue #1: cancellation with requested option marked and consent card shown.
  const card1 = issueCards[0] as HTMLElement
  expect(within(card1).getByText('Cancel booking')).toBeInTheDocument()
  expect(within(card1).getAllByText('TBOH-418230').length).toBeGreaterThanOrEqual(1)
  expect(within(card1).getByText('You asked for this')).toBeInTheDocument()
  fireEvent.click(within(card1).getByRole('button', { name: /What the assistant found/ }))
  expect(within(card1).getByText('Booking system · TBOH-418230')).toBeInTheDocument()

  // Issue #2: refund handed off with ticket ID.
  const card2 = issueCards[1] as HTMLElement
  expect(within(card2).getByText('Refund status')).toBeInTheDocument()
  expect(within(card2).getByText('TBOH-415907')).toBeInTheDocument()
  expect(within(card2).getByText('A ticket was raised for TBO operations')).toBeInTheDocument()
  expect(within(card2).getByRole('link', { name: 'Open the ticket' })).toHaveAttribute('href', '/agency/tickets/tkt_demo_f1')

  // Issue #3: reconfirmed with hotel confirmation number.
  const card3 = issueCards[2] as HTMLElement
  expect(within(card3).getByText('Reconfirmation')).toBeInTheDocument()
  expect(within(card3).getByText('TBOH-421664')).toBeInTheDocument()
  expect(within(card3).getByText(/Reconfirmed · HL-55102/)).toBeInTheDocument()
})

test('shows superseded consent struck through alongside replacement pending consent', () => {
  let state = F1_STREAM_EVENTS.reduce((acc, ev) => boardReducer(acc, ev), initialBoardState())
  state = boardReducer(state, {
    event: 'consent.requested',
    data: { ...F1_CONSENT_REQUEST, state: 'superseded' },
  })
  state = boardReducer(state, {
    event: 'consent.requested',
    data: {
      ...F1_CONSENT_REQUEST,
      id: 'con_f1_2',
      quote_hash: 'sha256_newquote99998888',
      state: 'pending',
      summary_text: 'Updated quote for TBOH-418230 after tier boundary.',
    },
  })

  renderWithQuery(<InvestigationBoard state={state} onConsentUpdated={() => {}} />)

  expect(screen.getByText(/Replaced by a new quote/i)).toBeInTheDocument()
  expect(screen.getByText('Updated quote for TBOH-418230 after tier boundary.')).toBeInTheDocument()
  // Exactly one consent is pending, so the chat "yes" hint appears once.
  expect(screen.getByText(/reply.*yes.*in chat/i)).toBeInTheDocument()
})

test('operation progress shows Completed only at verified and renders error on failed operation', () => {
  const baseState = F1_STREAM_EVENTS.reduce((acc, ev) => boardReducer(acc, ev), initialBoardState())

  // Submitted -> NOT Completed.
  const submitted = boardReducer(baseState, {
    event: 'operation.updated',
    data: { ...F1_OPERATION, state: 'submitted', attempts: 1 },
  })
  const { rerender } = renderWithQuery(<InvestigationBoard state={submitted} onConsentUpdated={() => {}} />)
  expect(screen.getByText('In progress (not yet verified)')).toBeInTheDocument()
  expect(screen.queryByText('Completed')).not.toBeInTheDocument()

  // Verified -> Completed and Cancelled and verified outcome.
  const verified = boardReducer(submitted, {
    event: 'operation.updated',
    data: {
      ...F1_OPERATION,
      state: 'verified',
      attempts: 1,
      external_ref: 'CXL-88412',
      refund_ref: 'RF-99104',
    },
  })
  rerender(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient()}>
      <InvestigationBoard state={verified} onConsentUpdated={() => {}} />
      </QueryClientProvider>
    </MemoryRouter>,
  )
  expect(screen.getByText('Completed')).toBeInTheDocument()
  expect(screen.getByText('Cancelled and verified')).toBeInTheDocument()
  expect(screen.getAllByText(/CXL-88412/).length).toBeGreaterThanOrEqual(1)

  // Failed -> displays last_error in alert.
  const failed = boardReducer(baseState, {
    event: 'operation.updated',
    data: {
      ...F1_OPERATION,
      state: 'failed',
      attempts: 2,
      last_error: { code: 'upstream_unavailable', detail: 'Supplier gateway timed out.' },
    },
  })
  rerender(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient()}>
      <InvestigationBoard state={failed} onConsentUpdated={() => {}} />
      </QueryClientProvider>
    </MemoryRouter>,
  )
  expect(screen.getByRole('alert')).toHaveTextContent('Supplier gateway timed out.')

  // Verified after a retry -> stale last_error alert is hidden.
  const recovered = boardReducer(failed, {
    event: 'operation.updated',
    data: {
      ...F1_OPERATION,
      state: 'verified',
      attempts: 3,
      external_ref: 'CXL-88412',
      last_error: { code: 'upstream_unavailable', detail: 'Supplier gateway timed out.' },
    },
  })
  rerender(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient()}>
      <InvestigationBoard state={recovered} onConsentUpdated={() => {}} />
      </QueryClientProvider>
    </MemoryRouter>,
  )
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  expect(screen.getByText('Completed')).toBeInTheDocument()
})

test('a missing detail reads as words, and goes once the agent finds the booking', () => {
  let state = F1_STREAM_EVENTS.reduce((acc, ev) => boardReducer(acc, ev), initialBoardState())
  const first = state.issues[0]
  state = boardReducer(state, { event: 'issue.identified', data: { ...first, missing: ['booking_ref'] }, sse_id: '901' })
  const { container, rerender } = renderWithQuery(<InvestigationBoard state={state} onConsentUpdated={() => {}} />)
  const card = container.querySelector('[data-issue-ordinal="1"]') as HTMLElement
  expect(within(card).getByText('Still needed: Booking reference')).toBeInTheDocument()

  // The agent re-announces the issue, with the same status, once it has found the booking.
  state = boardReducer(state, { event: 'issue.identified', data: { ...first, missing: [] }, sse_id: '902' })
  rerender(
    <MemoryRouter>
      <QueryClientProvider client={new QueryClient()}>
        <InvestigationBoard state={state} onConsentUpdated={() => {}} />
      </QueryClientProvider>
    </MemoryRouter>,
  )
  expect(screen.queryByText(/Still needed/)).not.toBeInTheDocument()
})
