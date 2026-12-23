import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { MemoryRouter } from 'react-router'
import { expect, test } from 'vitest'
import { setSession } from '@/api/session'
import { server } from '@/mocks/server'
import { ApprovalsPage } from './Approvals'
import type { Approval, Operation, Quote } from './ledger'
import { OperationsPanel } from './Operations'

const api = '*/api/v1/transactions'
const zero = { currency: 'INR', amount_minor: 0 } as const
const quote: Quote = {
  id: 'quo_a', quote_hash: 'hash-a', booking_ref: 'TBOH-418230', operation_type: 'cancel_booking',
  created_at: '2026-12-18T02:00:00Z', valid_until: '2099-12-18T02:30:00Z', item_ids: ['room'],
  policy_tier_label: 'Non-refundable', policy_version: 'v1', conditions_text: 'One stay only',
  breakdown: { charge: zero, refund: { ...zero, amount_minor: 6000000 }, fees: zero, waiver_applied: 'WV-30' },
}
const agent = { type: 'user', id: 'agent', display_name: 'Ticket owner' } as const
const operation: Operation = {
  id: 'opn_a', ticket_id: 'tkt_a', agency_id: 'agy_a', booking_ref: quote.booking_ref,
  type: 'cancel_booking', created_by: agent, attempts: 0, quote, state: 'awaiting_consent',
  history: [{ actor: agent, state: 'awaiting_consent', at: quote.created_at }],
}
const approval: Approval = {
  id: 'apr_a', operation_id: operation.id, state: 'pending', required_role: 'escalation_manager',
  reason: 'Refund exceeds threshold', operation: {
    ...operation, state: 'awaiting_approval', consent_id: 'cns_a', approval_id: 'apr_a',
    history: [{ state: 'consented', at: quote.created_at, actor: { ...agent, id: 'recorder', display_name: 'Recorder' } }],
  },
}

function login(role: 'ops_agent' | 'escalation_manager' | 'ops_lead' | 'admin', id: string) {
  setSession({ access_token: 'test', expires_at: '2099-01-01T00:00:00Z', principal: {
    role, user_id: id, display_name: id, supplier_id: null, acting_as: 'human', region: null, agency_id: null,
  } })
}

function display(queue = false, id = 'manager') {
  if (queue) login('escalation_manager', id)
  else login('ops_agent', 'agent')
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter>
    {queue ? <ApprovalsPage /> : <OperationsPanel ticketId="tkt_a" bookingRef={quote.booking_ref} />}
  </MemoryRouter></QueryClientProvider>)
  return userEvent.setup()
}

const button = (name: string) => screen.findByRole('button', { name })
const list = (items: unknown[]) => HttpResponse.json({ items, next_cursor: null })

test('previews the waiver, opens on the right ticket, records explicit agency consent and waits for review', async () => {
  const calls: unknown[] = []
  let items: Operation[] = []
  let ticket: string | null = null
  server.use(
    http.get(api + '/operations', ({ request }) => {
      ticket = new URL(request.url).searchParams.get('ticket_id')
      return list(items)
    }),
    http.post(api + '/quotes', async ({ request }) => {
      calls.push(await request.json())
      return HttpResponse.json(quote)
    }),
    http.post(api + '/operations', async ({ request }) => {
      calls.push(await request.json(), request.headers.get('Idempotency-Key'))
      items = [operation]
      return HttpResponse.json(operation)
    }),
    http.post(api + '/operations/opn_a/consent', async ({ request }) => {
      calls.push(await request.json(), request.headers.get('Idempotency-Key'))
      items = [approval.operation]
      return HttpResponse.json({ id: 'cns_a' })
    }),
  )
  const user = display()
  await user.click(await button('New operation'))
  await user.type(screen.getByLabelText(/Approved waiver ID/), 'wvr_a')
  await user.click(await button('Preview quote'))
  expect(await screen.findByText(/60,000/)).toBeVisible()
  expect(calls).toEqual([{ operation_type: 'cancel_booking', booking_ref: quote.booking_ref,
    item_ids: [], params: { waiver_id: 'wvr_a' } }])
  await user.click(await button('Open for consent'))
  expect(await button('Record consent')).toBeDisabled()
  await user.selectOptions(screen.getByLabelText('Agency decision'), 'approved')
  await user.type(screen.getByLabelText(/Evidence message/), 'msg_a')
  expect(await button('Record consent')).toBeDisabled()
  await user.click(screen.getByRole('checkbox'))
  await user.click(await button('Record consent'))
  expect(await screen.findByText(/Waiting for independent/)).toBeVisible()
  expect(screen.queryByText('Execute')).toBeNull()
  expect(ticket).toBe('tkt_a')
  expect(calls.slice(1)).toEqual([{ quote_id: quote.id, ticket_id: 'tkt_a' }, 'open-quo_a', {
    quote_hash: quote.quote_hash, decision: 'approved', channel: 'ops_console', evidence_message_id: 'msg_a',
    conditions: [{ type: 'max_charge', value: zero }, { type: 'waiver_approved', value: 'WV-30' }],
  }, 'approved-opn_a-quo_a'])
})

test('an independent manager reviews the 60,000 INR refund and must supply an approval note', async () => {
  let decision: unknown
  server.use(
    http.get('*/api/v1/agencies', () => list([{ id: 'agy_a', name: 'Merlion Path' }])),
    http.get('*/api/v1/tickets/tkt_a', () => HttpResponse.json({ ticket_number: 'OD-10890' })),
    http.get(api + '/approvals', () => list(decision ? [] : [approval])),
    http.post(api + '/approvals/apr_a/approve', async ({ request }) => {
      decision = await request.json()
      return HttpResponse.json({ ...approval, state: 'approved' })
    }),
  )
  const user = display(true)
  expect(await screen.findByText(/60,000/)).toBeVisible()
  expect(await screen.findByText('Merlion Path')).toBeVisible()
  expect(await screen.findByRole('link', { name: 'Open ticket OD-10890' })).toHaveAttribute('href', '/ops/tickets/tkt_a')
  expect(screen.getByText('Waiting for approval')).toBeVisible()
  expect(document.body).not.toHaveTextContent(/(?:agy|tkt|opn|cns|apr)_/)
  await user.click(await button('Approve'))
  const confirm = await button('Confirm approval')
  await user.type(screen.getByLabelText('Decision note'), '   ')
  expect(confirm).toBeDisabled()
  await user.type(screen.getByLabelText('Decision note'), 'Waiver checked')
  await user.click(confirm)
  expect(await screen.findByText('No pending approvals')).toBeVisible()
  expect(decision).toEqual({ note: 'Waiver checked' })
})

test('an unavailable ticket number still links to the ticket without showing internal IDs', async () => {
  server.use(
    http.get(api + '/approvals', () => list([approval])),
    http.get('*/api/v1/agencies', () => list([])),
    http.get('*/api/v1/tickets/tkt_a', () => HttpResponse.json({}, { status: 404 })),
  )
  display(true)
  expect(await screen.findByRole('link', { name: 'Open ticket' })).toHaveAttribute('href', '/ops/tickets/tkt_a')
  expect(document.body).not.toHaveTextContent(/(?:agy|tkt|opn|cns|apr)_/)
})

test('requester and recorder cannot approve, a lead can reject and switching to an agent clears the queue', async () => {
  let decision: unknown
  server.use(
    http.get(api + '/approvals', () => list([approval])),
    http.post(api + '/approvals/apr_a/reject', async ({ request }) => {
      decision = await request.json()
      return HttpResponse.json({ ...approval, state: 'rejected' })
    }),
  )
  const user = display(true, 'agent')
  expect(await button('Approve')).toBeDisabled()
  act(() => login('ops_lead', 'recorder'))
  expect(await button('Approve')).toBeDisabled()
  await user.click(await button('Reject'))
  await user.type(screen.getByLabelText('Decision note'), 'Terms incomplete')
  await user.click(await button('Confirm rejection'))
  await waitFor(() => expect(decision).toEqual({ note: 'Terms incomplete' }))
  act(() => login('ops_agent', 'other'))
  expect(await screen.findByText('Manager access required')).toBeVisible()
  expect(screen.queryByText(/60,000/)).toBeNull()
})

test('submits only on confirmation, retries with the same key and verifies the supplier receipt separately', async () => {
  let op: Operation = { ...approval.operation, state: 'approved' }
  const keys: (string | null)[] = []
  server.use(
    http.get(api + '/operations', () => list([op])),
    http.post(api + '/operations/opn_a/execute', ({ request }) => {
      expect(new URL(request.url).searchParams.get('expected_hash')).toBe(quote.quote_hash)
      keys.push(request.headers.get('Idempotency-Key'))
      if (keys.length === 1) {
        const error = { code: 'upstream_unavailable', detail: 'Supplier offline', title: 'Unavailable',
          status: 503, trace_id: 'trace', instance: '/execute', type: 'about:blank' }
        op = { ...op, state: 'failed', last_error: error, attempts: 1 }
        return HttpResponse.json(error, { status: 503 })
      }
      op = { ...op, state: 'submitted', last_error: null, attempts: 2 }
      return HttpResponse.json(op)
    }),
    http.post(api + '/operations/opn_a/verify', () => {
      op = { ...op, state: 'verified' }
      return HttpResponse.json(op)
    }),
  )
  const user = display()
  await user.click(await button('Execute'))
  expect(keys).toEqual([])
  await user.click(await button('Submit to supplier'))
  await user.click(await button('Retry submission'))
  await user.click(await button('Submit to supplier'))
  expect(await screen.findByText(/Waiting for supplier confirmation/)).toBeVisible()
  expect(keys).toEqual(['execute-opn_a-quo_a', 'execute-opn_a-quo_a'])
  expect(screen.queryByText('Verify receipt')).toBeNull()
  op = { ...op, state: 'confirmed', external_ref: 'EXT-1', refund_ref: 'REF-1' }
  await user.click(await button('Refresh operations'))
  await user.click(await button('Verify receipt'))
  expect(await screen.findByText('Verified')).toBeVisible()
  expect(screen.getByText(/REF-1/)).toBeVisible()
})

test('expired quotes require fresh consent and post-submission failures cannot be retried or withdrawn', async () => {
  let op: Operation = { ...operation, state: 'consented', quote: { ...quote, valid_until: '2000-01-01T00:00:00Z' } }
  server.use(
    http.get(api + '/operations', () => list([op])),
    http.post(api + '/operations/opn_a/requote', () => {
      op = { ...operation, quote: { ...quote, id: 'quo_b', quote_hash: 'hash-b' } }
      return HttpResponse.json(op)
    }),
  )
  const user = display()
  expect(await screen.findByText(/Quote expired/)).toBeVisible()
  expect(screen.queryByText('Execute')).toBeNull()
  await user.click(await button('Requote'))
  await user.click(await button('Replace quote and reset consent'))
  expect(await button('Record consent')).toBeDisabled()
  op = { ...op, state: 'failed', external_ref: 'EXT-2', last_error: {
    code: 'upstream_rejected', detail: 'Receipt mismatch', title: 'Rejected',
    status: 409, trace_id: 'trace', instance: '/verify', type: 'about:blank',
  } }
  await user.click(await button('Refresh operations'))
  expect(await screen.findByText(/Reconcile/)).toBeVisible()
  expect(screen.queryByText('Retry submission')).toBeNull()
  expect(screen.queryByText('Withdraw')).toBeNull()
  expect(screen.queryByText('Requote')).toBeNull()
})

test('keeps a waiver out of a date change and clears a quote preview on a staff switch', async () => {
  let body: unknown
  server.use(http.post(api + '/quotes', async ({ request }) => {
    body = await request.json()
    return HttpResponse.json({ ...quote, operation_type: 'change_dates', params: { check_in: '2099-12-21' } })
  }))
  const user = display()
  await user.click(await button('New operation'))
  await user.type(screen.getByLabelText(/Approved waiver ID/), 'wvr_a')
  await user.selectOptions(screen.getByLabelText(/Operation for/), 'change_dates')
  expect(await button('Preview quote')).toBeDisabled()
  fireEvent.change(screen.getByLabelText(/New check-in/), { target: { value: '2099-12-21' } })
  expect(await button('Preview quote')).toBeEnabled()
  await user.click(await button('Preview quote'))
  expect(await screen.findByText(/New check-in .*2099-12-21/)).toBeVisible()
  expect(body).toEqual({ operation_type: 'change_dates', booking_ref: quote.booking_ref,
    item_ids: [], params: { check_in: '2099-12-21' } })
  act(() => login('admin', 'other'))
  expect(await screen.findByText('No operations for this ticket.')).toBeVisible()
  expect(screen.queryByText('Open for consent')).toBeNull()
  expect(screen.queryByText('New operation')).toBeNull()
})

test('a decline requires renewed attestation and withdraws without executing', async () => {
  let body: unknown
  server.use(
    http.get(api + '/operations', () => list([{ ...operation, state: body ? 'withdrawn' : 'awaiting_consent' }])),
    http.post(api + '/operations/opn_a/consent', async ({ request }) => {
      body = await request.json()
      return HttpResponse.json({ id: 'cns_a' })
    }),
  )
  const user = display()
  const select = await screen.findByLabelText('Agency decision')
  await user.selectOptions(select, 'approved')
  await user.click(screen.getByRole('checkbox'))
  await user.selectOptions(select, 'declined')
  expect(await button('Record decline and withdraw')).toBeDisabled()
  await user.click(screen.getByRole('checkbox'))
  await user.click(await button('Record decline and withdraw'))
  expect(await screen.findByText('Withdrawn')).toBeVisible()
  expect(body).toEqual({ quote_hash: quote.quote_hash, decision: 'declined', channel: 'ops_console', conditions: [] })
  expect(screen.queryByText('Execute')).toBeNull()
})
