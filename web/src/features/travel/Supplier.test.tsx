import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { MemoryRouter, Route, Routes } from 'react-router'
import { expect, test } from 'vitest'
import { setSession } from '@/api/session'
import { server } from '@/mocks/server'
import { SideConversationsPanel, SupplierInbox, SupplierThread } from './Supplier'

const thread = {
  id: 'sdc_10996', subject: 'Dubai cancellation waiver', ticket_id: 'tkt_10996',
  status: 'awaiting_reply', created_at: '2026-12-18T04:30:00Z',
  participants: [{ kind: 'supplier', ref: 'sup_azure_creek', display_name: 'Azure Creek' }],
}
const ask = {
  id: 'sdm_request', side_conversation_id: thread.id,
  at: thread.created_at, author: { display_name: 'Anita', type: 'user' },
  body: 'Review this cancellation', structured: { kind: 'waiver_request', booking_ref: 'TBOH-418230',
    details: { waiver_id: 'wvr_airspace', reason_code: 'force_majeure_airspace' } },
}

function display(path = '/supplier/inbox', supplierId = 'sup_azure_creek') {
  const supplier = path.startsWith('/supplier')
  setSession({ access_token: 'test', expires_at: '2030-01-01T00:00:00Z', principal: {
    role: supplier ? 'supplier' : 'ops_agent', user_id: supplier ? 'usr_sup_azure' : 'usr_anita',
    display_name: supplier ? 'Reservations' : 'Anita', supplier_id: supplier ? supplierId : null,
    acting_as: 'human', region: null, agency_id: null,
  } })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><Routes>
    <Route path="/supplier/inbox" element={<SupplierInbox />} />
    <Route path="/supplier/threads/:sideConversationId" element={<SupplierThread />} />
    <Route path="/staff" element={<SideConversationsPanel ticketId="tkt_10996" />} />
  </Routes></MemoryRouter></QueryClientProvider>)
  return userEvent.setup()
}

test('the mock inbox recovers from a network error and accepts a supplier reply', async () => {
  server.use(
    http.get('*/api/v1/supplier-portal/inbox', () => HttpResponse.error(), { once: true }),
    http.get('*/api/v1/supply/side-conversations/:id/messages', () => HttpResponse.error(), { once: true }),
  )
  const user = display()
  expect(await screen.findByRole('alert')).toHaveTextContent("We couldn't load your inbox.")
  await user.click(screen.getByRole('button', { name: 'Retry' }))
  await user.click(await screen.findByRole('link', { name: /Dubai overbooking/ }))
  expect(await screen.findByRole('alert')).toHaveTextContent("We couldn't load the messages.")
  await user.click(screen.getByRole('button', { name: 'Retry' }))
  expect(await screen.findByText(/nearby alternative/)).toBeVisible()
  await user.selectOptions(screen.getByLabelText('Reply type'), 'confirmed')
  await user.type(screen.getByLabelText('Reply'), 'Room reserved.')
  await user.click(screen.getByRole('button', { name: 'Send reply' }))
  expect(await screen.findByText('Room reserved.', { selector: 'p' })).toBeVisible()
  await user.click(screen.getByRole('link', { name: 'Inbox' }))
  expect(await screen.findByRole('link', { name: /Dubai overbooking/ })).toHaveTextContent('Answered')
})

test('the mock inbox only shows the signed-in supplier their own thread', async () => {
  const user = display('/supplier/inbox', 'sup_lotus_bay')
  const refund = await screen.findByRole('link', { name: /Refund release/ })
  expect(screen.queryByText(/Dubai overbooking/)).toBeNull()
  await user.click(refund)
  expect(await screen.findByText(/our accounts team/)).toBeVisible()
})

test('an unchanged reply uses the same key after a lost response', async () => {
  const keys: (string | null)[] = []
  server.use(http.post('*/api/v1/supply/side-conversations/:id/messages', ({ request }) => {
    keys.push(request.headers.get('Idempotency-Key'))
    return HttpResponse.error()
  }))
  const user = display('/supplier/threads/sdc_10996')
  const reply = await screen.findByLabelText('Reply')
  await user.type(reply, 'Confirmed')
  const send = screen.getByRole('button', { name: 'Send reply' })
  await user.click(send)
  expect(await screen.findByRole('alert')).toHaveTextContent("We couldn't confirm delivery.")
  expect(reply).toHaveValue('Confirmed')
  await user.click(send)
  await screen.findByRole('alert')
  expect(keys[0]).toBeTruthy()
  expect(keys).toEqual([keys[0], keys[0]])
  await user.type(reply, ' today')
  await user.click(send)
  await screen.findByRole('alert')
  expect(keys[2]).toBeTruthy()
  expect(keys[2]).not.toBe(keys[0])
})

test('opens a supplier request and records an explicit decision with conditions', async () => {
  let decision: unknown
  server.use(
    http.get('*/api/v1/supplier-portal/inbox', () => HttpResponse.json([thread])),
    http.get('*/api/v1/supply/side-conversations/sdc_10996/messages', () => HttpResponse.json(decision ? [ask, {
      ...ask, id: 'sdm_reply', body: 'Approved today', structured: { outcome: 'approved', reference: 'WV-30',
        details: { waiver_id: 'wvr_airspace', conditions: 'One stay' } },
    }] : [ask])),
    http.post('*/api/v1/supplier-portal/waivers/wvr_airspace/decision', async ({ request }) => {
      decision = await request.json()
      return HttpResponse.json({ state: 'approved' })
    }),
  )
  const user = display()
  await user.click(await screen.findByText(thread.subject))
  expect(await screen.findByText(ask.body)).toBeVisible()
  expect(screen.getByRole('button', { name: 'Record decision' })).toBeDisabled()
  await user.selectOptions(screen.getByLabelText('Waiver decision'), 'approved')
  await user.type(screen.getByLabelText('Waiver conditions'), 'One stay')
  await user.type(screen.getByLabelText('Decision note'), 'Approved today')
  await user.click(screen.getByRole('button', { name: 'Record decision' }))
  expect(await screen.findByText('WV-30')).toBeVisible()
  expect(decision).toEqual({ outcome: 'approved', note: 'Approved today', conditions: 'One stay' })
  expect(screen.queryByLabelText('Waiver decision')).toBeNull()
})

test('cannot read a thread that is missing from the supplier inbox', async () => {
  server.use(http.get('*/api/v1/supplier-portal/inbox', () => HttpResponse.json([])))
  display('/supplier/threads/sdc_10996')
  expect(await screen.findByRole('alert')).toHaveTextContent('Conversation unavailable')
  expect(screen.queryByLabelText('Reply')).toBeNull()
})

test('staff replies go to the selected conversation with a retry key', async () => {
  let sent = false
  server.use(
    http.get('*/api/v1/supply/side-conversations', () => HttpResponse.json([thread])),
    http.get('*/api/v1/supply/side-conversations/sdc_10996/messages', () => HttpResponse.json(sent ? [ask] : [])),
    http.post('*/api/v1/supply/side-conversations/sdc_10996/messages', async ({ request }) => {
      const data = await request.json() as { body: string }
      sent = data.body === ask.body && !!request.headers.get('Idempotency-Key')
      return HttpResponse.json(ask)
    }),
  )
  const user = display('/staff')
  await user.click(await screen.findByText(thread.subject))
  await user.type(await screen.findByLabelText('Reply'), ask.body)
  expect(screen.getByText(/Recipients · Azure Creek/)).toBeVisible()
  await user.click(screen.getByRole('button', { name: 'Send reply' }))
  expect(await screen.findByText(ask.body, { selector: 'p' })).toBeVisible()
  expect(sent).toBe(true)
  expect(screen.queryByLabelText('Waiver decision')).toBeNull()
})
