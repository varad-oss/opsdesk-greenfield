import { http, HttpResponse } from 'msw'
import { DEMO_USERS } from '../iam/demo-users'
import { demoTickets, ticket as newTicket, type Ticket, type TicketMessage, type TimelineEvent } from './tickets'
import type { components } from '@/api/generated/cases'

type Escalation = components['schemas']['Escalation']
type CreateTicket = components['schemas']['CreateTicket']

let tickets: Ticket[] = demoTickets()
let messages: TicketMessage[] = []
let timeline: TimelineEvent[] = []
let escalations: Escalation[] = []
const ratings = new Map<string, components['schemas']['Rating']>()
const answered = new Map<string, TicketMessage>()

/** Tests call this first, so that one test never sees the changes of another. */
export function resetCases(next: Ticket[] = demoTickets()) {
  tickets = next
  messages = []
  timeline = []
  escalations = []
  answered.clear()
  ratings.clear()
}

const problem = (status: number, code: string, detail: string) =>
  HttpResponse.json(
    { type: 'about:blank', title: detail, status, detail, instance: '', code, trace_id: 'mock' },
    { status, headers: { 'Content-Type': 'application/problem+json' } },
  )
const missing = () => problem(404, 'not_found', 'No such ticket.')

function actor(request: Request) {
  const id = request.headers.get('Authorization')?.replace('Bearer mock.', '')
  const user = DEMO_USERS.find((candidate) => candidate.id === id)
  return { type: 'user' as const, id, display_name: user?.name ?? 'Unknown' }
}

const agencyOf = (request: Request) => DEMO_USERS.find((user) => user.id === actor(request).id)?.agency

/** Like the API: another agency's ticket does not exist for an agency user. */
const visible = (request: Request) =>
  tickets.filter((ticket) => !agencyOf(request) || ticket.agency_id === agencyOf(request))
const find = (request: Request, id: unknown) => visible(request).find((ticket) => ticket.id === id)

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

const REGIONS = ['india', 'middle_east', 'southeast_asia', 'europe', 'global']
// A few of the API's types of request.
const INTENTS = [
  ['refund_status', 'Refund status'],
  ['disruption_advisory', 'Travel advisory'],
  ['overbooking_relocation', 'Overbooking'],
].map(([code, label]) => ({ code, label, description: '', examples: [], active: true, parent_code: null }))

const VIEWS: Record<string, (ticket: Ticket, me?: string) => boolean> = {
  all: () => true,
  triage: (ticket) => !ticket.assignee_id && ticket.status !== 'escalated',
  mine: (ticket, me) => ticket.assignee_id === me,
  at_risk: (ticket) => ['at_risk', 'breached'].includes(ticket.sla.state),
}

export const handlers = [
  // Counted from the same tickets as the queues, so the two agree.
  http.get('*/api/v1/sla/summary', ({ request }) => {
    const open = visible(request).filter((ticket) => !['resolved', 'closed'].includes(ticket.status))
    const states = { breached: 0, at_risk: 0, ok: 0, paused: 0, met: 0 }
    for (const ticket of open) states[ticket.sla.state] += 1
    const { breached, at_risk, ok, paused } = states
    const unassigned = open.filter((ticket) => VIEWS.triage!(ticket)).length
    return HttpResponse.json({ open: open.length, breached, at_risk, ok, paused, unassigned })
  }),

  // Like the API: all, then every region, then every type of request, counted from the same tickets as the views.
  // Global is the whole world, as in the API.
  http.get('*/api/v1/views', ({ request }) => {
    const finished = new URL(request.url).searchParams.get('finished') === 'true'
    const open = finished ? tickets : tickets.filter((ticket) => !['resolved', 'closed'].includes(ticket.status))
    const count = (view: string, shown: (ticket: Ticket) => boolean) => ({ view, count: open.filter(shown).length })
    return HttpResponse.json([
      count('all', () => true),
      ...REGIONS.map((region) => count(`region:${region}`, (ticket) => region === 'global' || ticket.region === region)),
      ...INTENTS.map(({ code }) => count(`intent:${code}`, (ticket) => ticket.intent_code === code)),
    ])
  }),
  http.get('*/api/v1/views/:view', ({ params, request }) => {
    const [kind, value] = String(params.view).split(':')
    const shown =
      kind === 'region'
        ? (ticket: Ticket) => value === 'global' || ticket.region === value
        : kind === 'intent'
          ? (ticket: Ticket) => ticket.intent_code === value
          : VIEWS[String(params.view)]
    if (!shown) return problem(422, 'validation_failed', 'Unknown view')
    // Like the API: finished adds resolved and closed tickets to Browse's views only, never to the work queues.
    const finished = new URL(request.url).searchParams.get('finished') === 'true' && ['all', 'region', 'intent'].includes(kind)
    const open = finished ? tickets : tickets.filter((ticket) => !['resolved', 'closed'].includes(ticket.status))
    const items = open.filter((ticket) => shown(ticket, actor(request).id))
    if (params.view === 'at_risk') items.sort((a, b) => (a.sla.minutes_remaining ?? 0) - (b.sla.minutes_remaining ?? 0))
    return HttpResponse.json({ items, next_cursor: null })
  }),
  http.get('*/api/v1/tickets', ({ request }) => HttpResponse.json({ items: visible(request), next_cursor: null })),
  http.post('*/api/v1/tickets', async ({ request }) => {
    const body = (await request.json()) as CreateTicket
    const created = { ...newTicket(11021 + tickets.length, { ...body, priority: body.priority ?? 'p3' }), status: 'new' as const, created_by: actor(request) }
    tickets = [created, ...tickets]
    return HttpResponse.json(created, { status: 201 })
  }),
  http.post('*/api/v1/intents/suggest', async ({ request }) => {
    const { text } = (await request.json()) as { text: string }
    const code = /refund/i.test(text) ? 'refund_status' : 'other'
    const [confidence, rationale] = code === 'other' ? [0.1, 'no clear cue in the text'] : [0.5, "mentions 'refund'"]
    return HttpResponse.json([{ code, confidence, rationale }])
  }),
  http.get('*/api/v1/tickets/:id', ({ params, request }) => {
    const ticket = find(request, params.id)
    return ticket ? HttpResponse.json(ticket) : missing()
  }),
  // Only the booking links tickets here. The API knows more reasons.
  http.get('*/api/v1/tickets/:id/linked', ({ params, request }) => {
    const ticket = find(request, params.id)
    if (!ticket) return missing()
    const others = visible(request).filter((t) => t.id !== ticket.id && t.booking_ref && t.booking_ref === ticket.booking_ref)
    const link = { ticket_id: ticket.id, reason: 'same_booking', score: 1, created_at: ticket.created_at }
    return HttpResponse.json(others.map((other) => ({ ticket: other, link: { ...link, linked_ticket_id: other.id } })))
  }),
  http.patch('*/api/v1/tickets/:id', async ({ params, request }) => {
    const ticket = find(request, params.id)
    if (!ticket) return missing()
    const { intent_code } = (await request.json()) as Pick<Ticket, 'intent_code'>
    const fields = { intent_code, intent_source: 'manual' as const, intent_confidence: null }
    change(request, ticket, fields, 'ticket.updated', 'Type changed')
    return HttpResponse.json(ticket)
  }),
  http.get('*/api/v1/tickets/:id/rating', ({ params, request }) =>
    find(request, params.id) ? HttpResponse.json(ratings.get(String(params.id)) ?? null) : missing(),
  ),
  http.put('*/api/v1/tickets/:id/rating', async ({ params, request }) => {
    const ticket = find(request, params.id)
    if (!ticket) return missing()
    const given = (await request.json()) as components['schemas']['NewRating']
    const rating = { comment: null, ...given, ticket_id: ticket.id, rated_at: new Date().toISOString() }
    ratings.set(ticket.id, rating)
    return HttpResponse.json(rating)
  }),
  http.get('*/api/v1/tickets/:id/messages', ({ params, request }) =>
    HttpResponse.json({
      items: messages.filter((m) => m.ticket_id === params.id && (m.kind === 'public' || !agencyOf(request))),
      next_cursor: null,
    }),
  ),
  http.post('*/api/v1/tickets/:id/messages', async ({ params, request }) => {
    const ticket = find(request, params.id)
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
    const status = ticket.status === (agencyOf(request) ? 'resolved' : 'new') ? 'open' : ticket.status
    change(request, ticket, { status }, `message.${kind}`, kind === 'public' ? 'Reply sent' : 'Internal note added')
    return HttpResponse.json(message, { status: 201 })
  }),
  http.get('*/api/v1/tickets/:id/timeline', ({ params }) =>
    HttpResponse.json({ items: timeline.filter((event) => event.ticket_id === params.id), next_cursor: null }),
  ),
  http.post('*/api/v1/tickets/:id/status', async ({ params, request }) => {
    const ticket = find(request, params.id)
    if (!ticket) return missing()
    const { to, reason } = (await request.json()) as { to: Ticket['status']; reason?: string }
    change(request, ticket, { status: to }, 'ticket.status_changed', `Status: ${ticket.status} to ${to}`, { reason })
    return HttpResponse.json(ticket)
  }),
  http.post('*/api/v1/tickets/:id/assign', async ({ params, request }) => {
    const ticket = find(request, params.id)
    if (!ticket) return missing()
    const { assignee_id } = (await request.json()) as { assignee_id: string }
    change(request, ticket, { assignee_id }, 'ticket.assigned', `Assigned to ${assignee_id}`, { assignee_id })
    return HttpResponse.json(ticket)
  }),
  http.post('*/api/v1/tickets/:id/unassign', ({ params, request }) => {
    const ticket = find(request, params.id)
    if (!ticket) return missing()
    change(request, ticket, { assignee_id: null }, 'ticket.assigned', 'Moved to triage')
    return HttpResponse.json(ticket)
  }),
  http.post('*/api/v1/tickets/:id/route', ({ params, request }) => {
    const ticket = find(request, params.id)
    if (!ticket) return missing()
    const assignee_id = ticket.region === 'middle_east' ? 'usr_anita' : 'usr_mei'
    change(request, ticket, { assignee_id }, 'ticket.assigned', `Assigned to ${assignee_id}`, { assignee_id })
    return HttpResponse.json({ id: 'rtd_1', ticket_id: ticket.id, assignee_id, queue: ticket.queue, reason_text: 'Mock route' })
  }),
  http.post('*/api/v1/tickets/:id/escalate', async ({ params, request }) => {
    const ticket = find(request, params.id)
    if (!ticket) return missing()
    const { reason, to_user_id = null } = (await request.json()) as { reason: string; to_user_id?: string | null }
    const created_at = new Date().toISOString()
    const id = `esc_${escalations.length + 1}`
    const escalation: Escalation = {
      id, ticket_id: ticket.id, from_user_id: actor(request).id!, to_user_id, reason, state: 'open', created_at,
    }
    escalations.unshift(escalation)
    const summary = { escalation_id: id, state: 'open' as const, to_user_id, escalated_at: created_at }
    const fields = { status: 'escalated' as const, assignee_id: to_user_id, queue: 'escalations', escalation: summary }
    change(request, ticket, fields, 'ticket.escalated', 'Escalated', { escalation_id: id, reason, to_user_id })
    return HttpResponse.json(escalation, { status: 201 })
  }),
  http.get('*/api/v1/escalations', ({ request }) => {
    const state = new URL(request.url).searchParams.get('state')
    const items = escalations
      .filter((escalation) => !state || escalation.state === state)
      .map((escalation) => ({ ...escalation, ticket: tickets.find((ticket) => ticket.id === escalation.ticket_id) }))
    return HttpResponse.json({ items, next_cursor: null })
  }),
  http.post('*/api/v1/escalations/:id/:step', async ({ params, request }) => {
    const escalation = escalations.find(({ id }) => id === params.id)
    const ticket = escalation && find(request, escalation.ticket_id)
    if (!escalation || !ticket) return missing()
    const { note } = (await request.json()) as { note?: string }
    const me = actor(request).id!
    const [state, fields] = (
      {
        accept: ['accepted', { assignee_id: me }],
        resolve: ['resolved', { status: 'resolved' }],
        return: ['returned', { status: 'open', assignee_id: null }],
      } as const
    )[params.step as 'accept' | 'resolve' | 'return']
    escalation.state = state
    if (state === 'accepted') escalation.to_user_id = me
    const summary = { ...ticket.escalation!, state, to_user_id: escalation.to_user_id }
    change(request, ticket, { ...fields, escalation: summary }, `escalation.${state}`, `Escalation ${state}`, { reason: note })
    return HttpResponse.json(escalation)
  }),
  http.get('*/api/v1/tickets/:id/routing', () => HttpResponse.json([])),
  http.get('*/api/v1/intents', () => HttpResponse.json(INTENTS)),
  // An open stream that stays quiet. Tests that need an event replace this handler.
  http.get('*/api/v1/events/stream', () =>
    new HttpResponse(new ReadableStream(), { headers: { 'Content-Type': 'text/event-stream' } }),
  ),
]
