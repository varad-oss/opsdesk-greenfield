import { http, HttpResponse } from 'msw'
import { DEMO_USERS } from '../iam/demo-users'
import { demoTickets, type Ticket, type TicketMessage, type TimelineEvent } from './tickets'

let tickets: Ticket[] = demoTickets()
let messages: TicketMessage[] = []
let timeline: TimelineEvent[] = []
const answered = new Map<string, TicketMessage>()

/** Tests call this first, so that one test never sees the changes of another. */
export function resetCases(next: Ticket[] = demoTickets()) {
  tickets = next
  messages = []
  timeline = []
  answered.clear()
}

const problem = (status: number, code: string, detail: string) =>
  HttpResponse.json(
    { type: 'about:blank', title: detail, status, detail, instance: '', code, trace_id: 'mock' },
    { status, headers: { 'Content-Type': 'application/problem+json' } },
  )
const missing = () => problem(404, 'not_found', 'No such ticket.')
const find = (id: unknown) => tickets.find((ticket) => ticket.id === id)

function actor(request: Request) {
  const id = request.headers.get('Authorization')?.replace('Bearer mock.', '')
  const user = DEMO_USERS.find((candidate) => candidate.id === id)
  return { type: 'user' as const, id, display_name: user?.name ?? 'Unknown' }
}

function change(request: Request, ticket: Ticket, fields: Partial<Ticket>, type: string, summary: string, data = {}) {
  Object.assign(ticket, fields, { updated_at: new Date().toISOString() })
  timeline.push({
    id: `tle_${timeline.length + 1}`,
    ticket_id: ticket.id,
    type,
    actor: actor(request),
    summary,
    data,
    at: ticket.updated_at,
  })
}

const VIEWS: Record<string, (ticket: Ticket, me?: string) => boolean> = {
  triage: (ticket) => !ticket.assignee_id && ticket.status !== 'escalated',
  mine: (ticket, me) => ticket.assignee_id === me,
}

export const handlers = [
  http.get('*/api/v1/views/:view', ({ params, request }) => {
    const shown = VIEWS[String(params.view)]
    if (!shown) return problem(422, 'validation_failed', 'Unknown view')
    const open = tickets.filter((ticket) => !['resolved', 'closed'].includes(ticket.status))
    return HttpResponse.json({ items: open.filter((ticket) => shown(ticket, actor(request).id)), next_cursor: null })
  }),
  http.get('*/api/v1/tickets/:id', ({ params }) => {
    const ticket = find(params.id)
    return ticket ? HttpResponse.json(ticket) : missing()
  }),
  http.get('*/api/v1/tickets/:id/messages', ({ params }) =>
    HttpResponse.json({ items: messages.filter((m) => m.ticket_id === params.id), next_cursor: null }),
  ),
  http.post('*/api/v1/tickets/:id/messages', async ({ params, request }) => {
    const ticket = find(params.id)
    if (!ticket) return missing()
    const key = request.headers.get('Idempotency-Key') ?? ''
    const before = answered.get(key)
    if (before) return HttpResponse.json(before, { status: 201 })
    const { kind, body } = (await request.json()) as Pick<TicketMessage, 'kind' | 'body'>
    const message: TicketMessage = {
      id: `msg_${messages.length + 1}`,
      ticket_id: ticket.id,
      kind,
      body,
      author: actor(request),
      attachment_document_ids: [],
      created_at: new Date().toISOString(),
    }
    messages.push(message)
    answered.set(key, message)
    const status = ticket.status === 'new' ? 'open' : ticket.status
    change(request, ticket, { status }, `message.${kind}`, kind === 'public' ? 'Reply sent' : 'Internal note added')
    return HttpResponse.json(message, { status: 201 })
  }),
  http.get('*/api/v1/tickets/:id/timeline', ({ params }) =>
    HttpResponse.json({ items: timeline.filter((event) => event.ticket_id === params.id), next_cursor: null }),
  ),
  http.post('*/api/v1/tickets/:id/status', async ({ params, request }) => {
    const ticket = find(params.id)
    if (!ticket) return missing()
    const { to, reason } = (await request.json()) as { to: Ticket['status']; reason?: string }
    change(request, ticket, { status: to }, 'ticket.status_changed', `Status: ${ticket.status} to ${to}`, { reason })
    return HttpResponse.json(ticket)
  }),
  http.post('*/api/v1/tickets/:id/assign', async ({ params, request }) => {
    const ticket = find(params.id)
    if (!ticket) return missing()
    const { assignee_id } = (await request.json()) as { assignee_id: string }
    change(request, ticket, { assignee_id }, 'ticket.assigned', `Assigned to ${assignee_id}`, { assignee_id })
    return HttpResponse.json(ticket)
  }),
  http.get('*/api/v1/tickets/:id/routing', () => HttpResponse.json([])),
  http.get('*/api/v1/intents', () =>
    HttpResponse.json(
      [
        ['refund_status', 'Refund status'],
        ['disruption_advisory', 'Travel advisory'],
        ['overbooking_relocation', 'Overbooking'],
      ].map(([code, label]) => ({ code, label, description: '', examples: [], active: true, parent_code: null })),
    ),
  ),
  // An open stream that stays quiet. Tests that need an event replace this handler.
  http.get('*/api/v1/events/stream', () =>
    new HttpResponse(new ReadableStream(), { headers: { 'Content-Type': 'text/event-stream' } }),
  ),
]
