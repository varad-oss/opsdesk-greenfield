import { screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { beforeEach, expect, test } from 'vitest'
import { resetCases } from '@/api/fixtures/cases/handlers'
import { demoTickets, ticket } from '@/api/fixtures/cases/tickets'
import { server } from '@/mocks/server'
import { openAs } from './testing'

const open = (path: string, userId = 'usr_anita') => openAs(userId, path)

beforeEach(() => resetCases())

const row = async (name: RegExp) => (await screen.findByRole('link', { name })).closest('tr')!

const refusal = (status: number, code: string, detail: string) =>
  HttpResponse.json({ code, detail, status, title: detail }, { status })

test('triage shows unassigned tickets, and marks the ones the assistant raised', async () => {
  open('/ops/triage')
  const fromAssistant = await row(/delayed Phuket refund/)
  expect(within(fromAssistant).getByText('Assistant')).toBeInTheDocument()
  expect(await within(fromAssistant).findByText(/Monsoon Trails/)).toBeInTheDocument()
  expect(await within(fromAssistant).findByText('Refund status')).toBeInTheDocument()

  const urgent = await row(/Airspace closure/)
  expect(within(urgent).getByText('P1')).toBeInTheDocument()
  expect(within(urgent).getByText('At risk, 25m left')).toBeInTheDocument()
  expect(within(urgent).queryByText('Assistant')).not.toBeInTheDocument()
  expect(screen.queryByText(/overbooked for tonight/)).not.toBeInTheDocument()
})

test('my queue shows only the tickets assigned to me', async () => {
  open('/ops/mine')
  expect(await screen.findByRole('link', { name: /overbooked for tonight/ })).toBeInTheDocument()
  expect(screen.queryByText(/Airspace closure/)).not.toBeInTheDocument()
})

test('an empty queue says so, and a failed one offers to try again', async () => {
  const user = open('/ops/mine', 'usr_kiran')
  expect(await screen.findByText('No tickets are assigned to you')).toBeInTheDocument()

  server.use(http.get('*/api/v1/views/triage', () => refusal(403, 'forbidden', 'Not for you.'), { once: true }))
  await user.click(screen.getByRole('link', { name: 'Triage' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Not for you.')
  await user.click(screen.getByRole('button', { name: 'Try again' }))
  expect(await screen.findByRole('link', { name: /Airspace closure/ })).toBeInTheDocument()
})

test('a long queue loads the next page on request', async () => {
  const [first, second] = demoTickets()
  server.use(
    http.get('*/api/v1/views/triage', ({ request }) =>
      new URL(request.url).searchParams.get('cursor') === 'next'
        ? HttpResponse.json({ items: [second], next_cursor: null })
        : HttpResponse.json({ items: [first], next_cursor: 'next' }),
    ),
  )
  const user = open('/ops/triage')
  await user.click(await screen.findByRole('button', { name: 'Show more' }))
  expect(await screen.findByRole('link', { name: /Airspace closure/ })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: /delayed Phuket refund/ })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Show more' })).not.toBeInTheDocument()
})

test('a ticket created elsewhere appears without a reload', async () => {
  let stream!: ReadableStreamDefaultController<Uint8Array>
  server.use(
    http.get('*/api/v1/events/stream', () =>
      new HttpResponse(new ReadableStream<Uint8Array>({ start: (controller) => void (stream = controller) }), {
        headers: { 'Content-Type': 'text/event-stream' },
      }),
    ),
  )
  open('/ops/triage')
  await screen.findByRole('link', { name: /Airspace closure/ })
  await waitFor(() => expect(stream).toBeDefined())

  const added = ticket(11020, { title: 'Wheelchair at check-in', agency_id: 'agy_bnr', requester_id: 'usr_arjun_bnr' })
  resetCases([added, ...demoTickets()])
  const event = { id: 'evt_1', type: 'cases.ticket.created', subject: added.id, data: { ticket_id: added.id } }
  stream.enqueue(new TextEncoder().encode(`id: evt_1\nevent: ${event.type}\ndata: ${JSON.stringify(event)}\n\n`))
  expect(await screen.findByRole('link', { name: /Wheelchair at check-in/ })).toBeInTheDocument()
})

test('the ticket page shows who, what and by when, with the deadline in hotel time', async () => {
  const user = open('/ops/triage')
  await user.click(await screen.findByRole('link', { name: /Airspace closure/ }))
  expect(await screen.findByRole('heading', { level: 1, name: /Airspace closure/ })).toBeInTheDocument()
  expect(screen.getByText('OD-11007')).toBeInTheDocument()
  expect(screen.getByText('At risk, 25m left')).toBeInTheDocument()

  const details = screen.getByRole('region', { name: 'Details' })
  expect(await within(details).findByText('Falcon Crest Tours')).toBeInTheDocument()
  expect(within(details).getByText('Layla')).toBeInTheDocument()
  expect(within(details).getByText(/18 Dec.*14:00.*Dubai/)).toBeInTheDocument()
  expect(within(details).getByText('Nobody yet')).toBeInTheDocument()
})

test('the ticket page has every slot, and leaves out the booking when there is none', async () => {
  const user = open('/ops/tickets/tkt_11015')
  expect(await screen.findByText('2 linked tickets')).toBeInTheDocument()
  for (const slot of ['Booking', 'Documents', 'Copilot']) {
    expect(screen.getByRole('heading', { name: slot })).toBeInTheDocument()
  }
  for (const tab of ['Side conversations', 'Operations']) {
    await user.click(screen.getByRole('tab', { name: tab }))
    expect(await screen.findByRole('heading', { name: tab })).toBeInTheDocument()
  }
  expect(await screen.findByText('No agent brief for this ticket')).toBeInTheDocument()
})

test('staff see where the type came from and can correct it', async () => {
  const [first] = demoTickets()
  resetCases([{ ...first!, intent_code: 'overbooking_relocation', intent_source: 'suggested', intent_confidence: 0.48 }])
  const user = open('/ops/tickets/tkt_11015')
  const details = await screen.findByRole('region', { name: 'Details' })
  expect(await within(details).findByText('Overbooking')).toBeInTheDocument()
  expect(within(details).getByText('Suggested, 48% match')).toBeInTheDocument()

  await user.click(within(details).getByRole('button', { name: 'Change type' }))
  const dialog = await screen.findByRole('dialog', { name: 'Change type of request' })
  const suggestion = await within(dialog).findByRole('button', { name: 'Use “Refund status”' })
  expect(suggestion).toHaveAccessibleDescription("50% match: mentions 'refund'")
  await user.click(suggestion)
  expect(within(dialog).getByLabelText('Type of request')).toHaveDisplayValue('Refund status')
  await user.click(within(dialog).getByRole('button', { name: 'Save type' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(await within(details).findByText('Refund status')).toBeInTheDocument()
  expect(within(details).queryByText(/% match/)).not.toBeInTheDocument()
})

test('a refused correction keeps the dialog open and says why', async () => {
  server.use(http.patch('*/api/v1/tickets/:id', () => refusal(403, 'forbidden', 'Not for you.')))
  const user = open('/ops/tickets/tkt_11015')
  await user.click(await screen.findByRole('button', { name: 'Change type' }))
  const dialog = await screen.findByRole('dialog', { name: 'Change type of request' })
  await user.selectOptions(within(dialog).getByLabelText('Type of request'), 'Overbooking')
  await user.click(within(dialog).getByRole('button', { name: 'Save type' }))
  expect(await within(dialog).findByRole('alert')).toHaveTextContent('Not for you.')
})

test('linked tickets say why they are linked, and open on a click', async () => {
  const user = open('/ops/tickets/tkt_11015')
  const panel = await screen.findByRole('region', { name: 'Linked tickets' })
  const [newest, oldest, ...others] = await within(panel).findAllByRole('listitem')
  expect(others).toEqual([])
  expect(newest).toHaveTextContent('OD-10988')
  expect(newest).toHaveTextContent('Same booking')
  expect(newest).toHaveTextContent('Pending')
  expect(oldest).toHaveTextContent('OD-10941')
  expect(oldest).toHaveTextContent('Resolved')

  await user.click(within(newest!).getByRole('link', { name: 'Kapoor refund has not arrived' }))
  expect(await screen.findByRole('heading', { level: 1, name: 'Kapoor refund has not arrived' })).toBeInTheDocument()
})

test('a long list of linked tickets starts short, with the possible duplicate first', async () => {
  const links = Array.from({ length: 7 }, (_, n) => {
    const other = ticket(10900 + n, { title: `Earlier refund ${n}`, agency_id: 'agy_mns', requester_id: 'usr_priya_mns' })
    const reason = n === 0 ? 'duplicate' : 'same_agency_intent'
    return { ticket: other, link: { ticket_id: 'tkt_11015', linked_ticket_id: other.id, reason, score: 0.95, created_at: other.created_at } }
  })
  server.use(http.get('*/api/v1/tickets/:id/linked', () => HttpResponse.json(links)))
  const user = open('/ops/tickets/tkt_11015')
  const panel = await screen.findByRole('region', { name: 'Linked tickets' })
  expect((await within(panel).findAllByRole('listitem')).map((item) => item.textContent)[0]).toMatch(/Possible duplicate/)
  expect(within(panel).getAllByRole('listitem')).toHaveLength(5)
  expect(within(panel).getAllByText('Same type of request')).toHaveLength(4)
  await user.click(within(panel).getByRole('button', { name: 'Show all 7' }))
  expect(within(panel).getAllByRole('listitem')).toHaveLength(7)
})

test('a ticket without linked tickets has no panel, and a failed list can be tried again', async () => {
  const user = open('/ops/tickets/tkt_11007')
  await screen.findByRole('heading', { level: 1, name: /Airspace closure/ })
  expect(screen.queryByRole('region', { name: 'Linked tickets' })).not.toBeInTheDocument()

  server.use(http.get('*/api/v1/tickets/:id/linked', () => refusal(403, 'forbidden', 'Not for you.'), { once: true }))
  await user.click(screen.getByRole('link', { name: 'Triage' }))
  await user.click(await screen.findByRole('link', { name: /delayed Phuket refund/ }))
  const panel = await screen.findByRole('region', { name: 'Linked tickets' })
  expect(await within(panel).findByRole('alert')).toHaveTextContent('Not for you.')
  await user.click(within(panel).getByRole('button', { name: 'Try again' }))
  expect(await within(panel).findByText('OD-10988')).toBeInTheDocument()
})

test('a ticket without a booking has no booking card', async () => {
  open('/ops/tickets/tkt_10996')
  await screen.findByRole('heading', { level: 1 })
  expect(screen.queryByRole('heading', { name: 'Booking' })).not.toBeInTheDocument()
})

test('the routing reason of the latest decision is shown', async () => {
  server.use(
    http.get('*/api/v1/tickets/:id/routing', () =>
      HttpResponse.json([{ reason_text: 'India desk' }, { reason_text: 'Middle East desk, P1, Anita' }]),
    ),
  )
  open('/ops/tickets/tkt_11007')
  expect(await screen.findByText('Middle East desk, P1, Anita')).toBeInTheDocument()
  expect(screen.queryByText('India desk')).not.toBeInTheDocument()
})

test('a missing ticket says so', async () => {
  open('/ops/tickets/tkt_nope')
  expect(await screen.findByText('Ticket not found')).toBeInTheDocument()
})

test('a reply goes to the agency and a note stays inside, each with its own draft', async () => {
  const sent: unknown[] = []
  server.events.on('request:start', async ({ request }) => {
    if (request.method === 'POST' && request.url.endsWith('/messages')) sent.push(await request.clone().json())
  })
  const user = open('/ops/tickets/tkt_11007')
  const reply = await screen.findByLabelText('Reply to the agency')
  expect(screen.getByRole('button', { name: 'Send reply' })).toBeDisabled()
  await user.type(reply, 'We are calling the hotel.')

  // Switching never carries an unsent reply into a note, or a note into a reply.
  await user.click(screen.getByRole('tab', { name: 'Internal note' }))
  const note = screen.getByRole('textbox', { name: 'Internal note' })
  expect(note).toHaveValue('')
  await user.type(note, 'Duty manager is Samir.')
  await user.click(screen.getByRole('button', { name: 'Add note' }))
  const thread = screen.getByRole('list', { name: 'Conversation' })
  expect(await within(thread).findByText('Duty manager is Samir.')).toBeInTheDocument()
  expect(within(thread).getByText('Internal note')).toBeInTheDocument()

  // A look at the history does not lose the draft either.
  await user.click(screen.getByRole('tab', { name: 'History' }))
  await user.click(screen.getByRole('tab', { name: 'Conversation' }))
  expect(screen.getByLabelText('Reply to the agency')).toHaveValue('We are calling the hotel.')
  await user.click(screen.getByRole('button', { name: 'Send reply' }))
  expect(
    await within(screen.getByRole('list', { name: 'Conversation' })).findByText('We are calling the hotel.'),
  ).toBeInTheDocument()
  await waitFor(() => expect(screen.getByLabelText('Reply to the agency')).toHaveValue(''))
  expect(sent).toMatchObject([
    { kind: 'internal', body: 'Duty manager is Samir.' },
    { kind: 'public', body: 'We are calling the hotel.' },
  ])
  server.events.removeAllListeners()
})

test('a reply that fails keeps the text, and the retry reuses its key', async () => {
  const keys: (string | null)[] = []
  server.use(
    http.post('*/api/v1/tickets/:id/messages', ({ request }) => {
      keys.push(request.headers.get('Idempotency-Key'))
      return keys.length === 1 ? refusal(503, 'upstream_unavailable', 'Try again shortly.') : undefined
    }),
  )
  const user = open('/ops/tickets/tkt_11007')
  await user.type(await screen.findByLabelText('Reply to the agency'), 'Hello')
  await user.click(screen.getByRole('button', { name: 'Send reply' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Try again shortly.')
  expect(screen.getByLabelText('Reply to the agency')).toHaveValue('Hello')

  await user.click(screen.getByRole('button', { name: 'Send reply' }))
  expect(await within(screen.getByRole('list', { name: 'Conversation' })).findByText('Hello')).toBeInTheDocument()
  expect(keys[0]).toBeTruthy()
  expect(keys[1]).toBe(keys[0])

  await user.type(screen.getByLabelText('Reply to the agency'), 'Hello')
  await user.click(screen.getByRole('button', { name: 'Send reply' }))
  await waitFor(() => expect(keys).toHaveLength(3))
  expect(keys[2]).not.toBe(keys[0])
})

test('an agent takes a ticket, and the history names them', async () => {
  const user = open('/ops/tickets/tkt_11007')
  await user.click(await screen.findByRole('button', { name: 'Assign to me' }))
  const details = screen.getByRole('region', { name: 'Details' })
  expect(await within(details).findByText('Anita')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Assign to me' })).not.toBeInTheDocument()

  await user.click(screen.getByRole('tab', { name: 'History' }))
  expect(await screen.findByText('Assigned to Anita')).toBeInTheDocument()
})

test('resolving asks for confirmation and records the reason', async () => {
  const user = open('/ops/tickets/tkt_11007')
  await user.click(await screen.findByRole('button', { name: 'Resolve' }))
  const dialog = await screen.findByRole('dialog', { name: 'Resolve OD-11007' })
  await user.type(within(dialog).getByLabelText('Reason (optional)'), 'Guests moved to Friday')
  await user.click(within(dialog).getByRole('button', { name: 'Resolve' }))
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  expect(await screen.findByText('Resolved')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Close ticket' })).toBeInTheDocument()

  await user.click(screen.getByRole('tab', { name: 'History' }))
  expect(await screen.findByText('Guests moved to Friday')).toBeInTheDocument()
})

test.each([
  ['new', ['Reassign', 'Escalate', 'Mark as open', 'Resolve']],
  ['open', ['Reassign', 'Escalate', 'Mark as pending', 'Resolve']],
  ['pending', ['Reassign', 'Escalate', 'Mark as open', 'Resolve']],
  ['escalated', []],
  ['resolved', ['Close ticket']],
  ['closed', []],
] as const)('a ticket that is %s offers only the changes the server allows', async (status, expected) => {
  resetCases([ticket(1, { title: 'One', agency_id: 'agy_mns', requester_id: 'usr_priya_mns', assignee_id: 'usr_mei', status })])
  open('/ops/tickets/tkt_1')
  await screen.findByRole('heading', { level: 1 })
  const actions = within(screen.getByRole('group', { name: 'Ticket actions' })).queryAllByRole('button')
  expect(actions.map((button) => button.textContent)).toEqual(expected)
})

test('a refused change shows the reason and the current ticket', async () => {
  server.use(
    http.post('*/api/v1/tickets/:id/status', () =>
      refusal(409, 'invalid_transition', 'A ticket cannot go from closed to pending.'),
    ),
  )
  const user = open('/ops/tickets/tkt_11007')
  await user.click(await screen.findByRole('button', { name: 'Mark as pending' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('cannot go from closed to pending')
})
