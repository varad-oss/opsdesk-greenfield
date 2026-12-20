import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { expect, test, vi } from 'vitest'
import { api } from '@/api/client'
import { setSession } from '@/api/session'
import { server } from '@/mocks/server'
import { DocumentList } from './slots'

const doc = { id: 'doc_a', status: 'uploaded', filename: 'notice.pdf' }
const analysis = {
  id: 'dan_a', document_id: doc.id, doc_type: 'airline_cancellation_notice', doc_type_confidence: 0.97,
  extraction_method: 'text_layer', relevance: { relevant: true, reason: 'Flight evidence' },
  fields: { flight: { value: 'SI 421', confidence: 0.95, page: 1 }, document_number: {
    value: '****0012', confidence: 0.95, masked: true, page: 1,
  } },
  checks: [{ check: 'pnr_match', status: 'fail', expected: 'Q7M4TZ', found: 'Q7M4T2',
    source: { ref: 'TBOH-418230', label: 'Booking' } }],
  discrepancies: ['Different PNR'], authenticity_signals: [], suspected_instructions: false,
}

function login(user: string) {
  setSession({ access_token: 'test', expires_at: '2099-01-01T00:00:00Z', principal: {
    role: 'ops_agent', user_id: user, display_name: user, supplier_id: null,
    acting_as: 'human', region: null, agency_id: null,
  } })
}

function show() {
  login('anita')
  server.use(http.get('*/api/v1/tickets/tkt_a', () => HttpResponse.json({ booking_ref: 'TBOH-418230' })))
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><DocumentList ticketId="tkt_a" /></QueryClientProvider>)
  return userEvent.setup()
}

test('reads paginated ticket attachments once, compares the linked booking and clears data on user changes', async () => {
  let sent: unknown
  let visible = true
  server.use(
    http.get('*/api/v1/tickets/tkt_a/messages', ({ request }) =>
      new URL(request.url).searchParams.get('cursor')
        ? HttpResponse.json({ items: [{ attachment_document_ids: visible ? ['doc_a', 'doc_a'] : [] }] })
        : HttpResponse.json({ items: [], next_cursor: 'page2' })),
    http.get('*/api/v1/documents/doc_a', () => HttpResponse.json(doc)),
    http.post('*/api/v1/documents/doc_a/analyze', async ({ request }) => {
      sent = await request.json()
      return HttpResponse.json(analysis)
    }),
  )
  const user = show()
  await user.click(await screen.findByRole('button', { name: 'Analyze document' }))
  expect(await screen.findByText('Different PNR')).toBeVisible()
  expect(sent).toEqual({ booking_ref: 'TBOH-418230' })
  expect(screen.getByText('Expected · Q7M4TZ')).toBeVisible()
  expect(screen.getByText('Found · Q7M4T2')).toBeVisible()
  expect(screen.getByText('Masked')).toBeVisible()
  visible = false
  act(() => login('omar'))
  expect(await screen.findByText('No documents attached.')).toBeVisible()
  expect(screen.queryByText('Different PNR')).toBeNull()
})

test('blocks oversized evidence and displays failed multipart upload feedback', async () => {
  // jsdom cannot serialize File bytes here. Playwright exercises the multipart transport.
  const post = vi.spyOn(api, 'POST').mockRejectedValueOnce(new Error('Invalid PDF'))
  server.use(
    http.get('*/api/v1/tickets/tkt_a/messages', () => HttpResponse.json({ items: [] })),
  )
  const user = show()
  const input = await screen.findByLabelText('Choose evidence')
  const attach = screen.getByRole('button', { name: 'Attach to ticket' })
  await user.upload(input, new File([new Uint8Array(10 * 1024 * 1024 + 1)], 'large.pdf', { type: 'application/pdf' }))
  expect(attach).toBeDisabled()
  await user.upload(input, new File(['bad'], 'bad.pdf', { type: 'application/pdf' }))
  await user.click(attach)
  expect(await screen.findByRole('alert')).toHaveTextContent('Invalid PDF')
  expect(post).toHaveBeenCalledWith('/api/v1/documents', expect.objectContaining({
    params: { query: { ticket_id: 'tkt_a' } },
  }))
  post.mockRestore()
})
