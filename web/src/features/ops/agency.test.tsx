import { screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { beforeEach, expect, test } from 'vitest'
import { resetCases } from '@/api/fixtures/cases/handlers'
import { demoTickets, ticket } from '@/api/fixtures/cases/tickets'
import { server } from '@/mocks/server'
import { openAs } from './testing'

beforeEach(() => resetCases())

const PRIYA = 'usr_priya_mns'
const mine = { agency_id: 'agy_mns', requester_id: PRIYA }

test('an agency sees its own tickets with their status and nothing of the desk', async () => {
  openAs(PRIYA, '/agency/tickets')
  const row = (await screen.findByRole('link', { name: /delayed Phuket refund/ })).closest('tr')!
  expect(within(row).getByText('New')).toBeInTheDocument()
  expect(within(row).getByText('TBOH-415907')).toBeInTheDocument()
  expect(await within(row).findByText('Refund status')).toBeInTheDocument()
  expect(screen.queryByText(/Airspace closure/)).not.toBeInTheDocument()
  expect(screen.queryByText('P3')).not.toBeInTheDocument()
  expect(screen.queryByText(/10h/)).not.toBeInTheDocument()
})

test('an agency without tickets is told how to raise one', async () => {
  resetCases([])
  openAs(PRIYA, '/agency/tickets')
  expect(await screen.findByText('You have no tickets yet')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'New ticket' })).toBeInTheDocument()
})

test("another agency's ticket is not found", async () => {
  openAs(PRIYA, '/agency/tickets/tkt_11007')
  expect(await screen.findByText('Ticket not found')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Go to your tickets' })).toHaveAttribute('href', '/agency/tickets')
})

test('the ticket shows the conversation and the booking, and no staff controls', async () => {
  const user = openAs(PRIYA, '/agency/tickets')
  await user.click(await screen.findByRole('link', { name: /delayed Phuket refund/ }))
  expect(await screen.findByRole('heading', { level: 1, name: /delayed Phuket refund/ })).toBeInTheDocument()
  expect(within(screen.getByRole('list', { name: 'Conversation' })).getByText(/RF-77120 is 9 days old/)).toBeInTheDocument()
  expect(screen.getByText('TBOH-415907')).toBeInTheDocument()
  for (const name of ['Internal note', 'History', 'Agent trace']) {
    expect(screen.queryByRole('tab', { name })).not.toBeInTheDocument()
  }
  expect(screen.queryByRole('button', { name: /Resolve|Assign/ })).not.toBeInTheDocument()
})

test('the agency replies, and its reply opens a resolved ticket again', async () => {
  resetCases([ticket(1, { ...mine, title: 'One', status: 'resolved' })])
  const user = openAs(PRIYA, '/agency/tickets/tkt_1')
  expect(await screen.findByText('Resolved')).toBeInTheDocument()
  expect(screen.getByText(/within 7 days/)).toBeInTheDocument()
  await user.type(screen.getByLabelText('Message to the operations team'), 'It is still missing.')
  await user.click(screen.getByRole('button', { name: 'Send' }))
  expect(await within(screen.getByRole('list', { name: 'Conversation' })).findByText('It is still missing.')).toBeInTheDocument()
  expect(await screen.findByText('Open')).toBeInTheDocument()
})

test('a closed ticket takes no more messages', async () => {
  resetCases([ticket(1, { ...mine, title: 'One', status: 'closed' })])
  openAs(PRIYA, '/agency/tickets/tkt_1')
  expect(await screen.findByText(/This ticket is closed/)).toBeInTheDocument()
  expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
})

async function openForm() {
  const user = openAs(PRIYA, '/agency/tickets')
  await user.click(await screen.findByRole('button', { name: 'New ticket' }))
  return user
}

function recordCreates() {
  const sent: { body: Record<string, unknown>; key: string | null }[] = []
  server.use(
    http.post('*/api/v1/tickets', async ({ request }) => {
      sent.push({
        body: (await request.clone().json()) as Record<string, unknown>,
        key: request.headers.get('Idempotency-Key'),
      })
    }),
  )
  return sent
}

test('a new ticket takes the suggested type and opens once it is raised', async () => {
  const sent = recordCreates()
  const user = await openForm()
  await user.type(screen.getByLabelText('Subject'), 'Kapoor refund')
  await user.type(screen.getByLabelText('Details'), 'The refund has not arrived.')
  await user.type(screen.getByLabelText('Booking reference (optional)'), ' tboh-415907')
  const suggestion = await screen.findByRole('button', { name: 'Use “Refund status”' })
  expect(suggestion).toHaveAccessibleDescription("50% match: mentions 'refund'")
  await user.click(suggestion)
  expect(screen.getByLabelText('Type of request')).toHaveDisplayValue('Refund status')
  await user.click(screen.getByRole('button', { name: 'Raise ticket' }))

  expect(await screen.findByRole('heading', { level: 1, name: 'Kapoor refund' })).toBeInTheDocument()
  expect(sent).toHaveLength(1)
  expect(sent[0].key).toBeTruthy()
  expect(sent[0].body).toMatchObject({
    ...mine,
    title: 'Kapoor refund',
    description: 'The refund has not arrived.',
    booking_ref: 'TBOH-415907',
    intent_code: 'refund_status',
    intent_source: 'suggested',
    created_via: 'portal',
  })
})

test('the type can be chosen by hand or left open, and a weak guess is not offered', async () => {
  const sent = recordCreates()
  const user = await openForm()
  await user.type(screen.getByLabelText('Subject'), 'A general question')
  await user.type(screen.getByLabelText('Details'), 'Please call us back.')
  await new Promise((done) => setTimeout(done, 700))
  expect(screen.queryByRole('button', { name: /^Use/ })).not.toBeInTheDocument()
  await user.selectOptions(screen.getByLabelText('Type of request'), 'Overbooking')
  await user.selectOptions(screen.getByLabelText('Type of request'), 'Not sure')
  await user.click(screen.getByRole('button', { name: 'Raise ticket' }))
  await screen.findByRole('heading', { level: 1, name: 'A general question' })
  expect(sent[0].body).not.toHaveProperty('intent_code')
  expect(sent[0].body).not.toHaveProperty('booking_ref')
})

test('a refused ticket keeps the form, explains the field, and a plain retry reuses the key', async () => {
  const keys: (string | null)[] = []
  server.use(
    http.post('*/api/v1/tickets', ({ request }) => {
      keys.push(request.headers.get('Idempotency-Key'))
      if (keys.length > 2) return undefined
      const errors = [{ field: 'body.booking_ref', message: 'No such booking for this agency' }]
      return HttpResponse.json(
        { code: 'validation_failed', detail: 'Check the fields.', status: 422, title: 'Invalid', errors },
        { status: 422 },
      )
    }),
  )
  const user = await openForm()
  await user.type(screen.getByLabelText('Subject'), 'Help')
  await user.type(screen.getByLabelText('Details'), 'Please')
  const booking = screen.getByLabelText('Booking reference (optional)')
  await user.type(booking, 'TBOH-999999')
  await user.click(screen.getByRole('button', { name: 'Raise ticket' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('No such booking for this agency')
  await user.click(screen.getByRole('button', { name: 'Raise ticket' }))
  await waitFor(() => expect(keys).toHaveLength(2))
  expect(keys[1]).toBe(keys[0])

  await user.clear(booking)
  await user.click(screen.getByRole('button', { name: 'Raise ticket' }))
  expect(await screen.findByRole('heading', { level: 1, name: 'Help' })).toBeInTheDocument()
  expect(keys[2]).not.toBe(keys[0])
})

test('a reply from the desk appears without a reload', async () => {
  let stream!: ReadableStreamDefaultController<Uint8Array>
  server.use(
    http.get('*/api/v1/events/stream', () =>
      new HttpResponse(new ReadableStream<Uint8Array>({ start: (controller) => void (stream = controller) }), {
        headers: { 'Content-Type': 'text/event-stream' },
      }),
    ),
  )
  openAs(PRIYA, '/agency/tickets/tkt_11015')
  await screen.findByText('New')
  await waitFor(() => expect(stream).toBeDefined())
  const [first] = demoTickets()
  resetCases([{ ...first, status: 'pending' }])
  const event = { type: 'cases.message.added', subject: 'tkt_11015' }
  stream.enqueue(new TextEncoder().encode(`id: e1\nevent: ${event.type}\ndata: ${JSON.stringify(event)}\n\n`))
  expect(await screen.findByText('Pending')).toBeInTheDocument()
})
