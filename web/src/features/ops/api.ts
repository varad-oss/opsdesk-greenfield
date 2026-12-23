import { useRef } from 'react'
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ApiError, useSse } from '@/api/client'
import type { Page, Role, TicketStatus } from '@/api/common'
import { STAFF } from '@/app/routes'
import type { components as cases } from '@/api/generated/cases'
import type { paths as exports } from '@/api/generated/exports'
import type { components as insights } from '@/api/generated/insights'

export type Ticket = cases['schemas']['Ticket']
export type TicketMessage = cases['schemas']['TicketMessage']
export type LinkedTicket = cases['schemas']['LinkedTicket']
export type Theme = insights['schemas']['Theme']
export type ProductSystem = insights['schemas']['ProductLink']['system']
export type ExportFormat = 'csv' | 'ndjson'
type ExportQuery = NonNullable<exports['/api/v1/exports/tickets.csv']['get']['parameters']['query']>
export type ExportFilters = Pick<ExportQuery, 'status' | 'priority' | 'region' | 'intent_code'>
export type MessageKind = Exclude<TicketMessage['kind'], 'system'>

export type NewTicket = Omit<cases['schemas']['CreateTicket'], 'attachment_document_ids' | 'created_via' | 'tags'>
export type IntentCode = NonNullable<NewTicket['intent_code']>

export type Queue = 'all' | 'triage' | 'mine' | 'at_risk' | `region:${string}` | `intent:${string}`

/** Who works the escalation queue (backend `cases/api.py`, EscalationDesk). */
export const ESCALATION_DESK: Role[] = ['escalation_manager', 'ops_lead', 'admin']

const queueKey = ['ops', 'queue']
const themesKey = ['ops', 'themes']
const ticketKey = (id: string) => ['ops', 'ticket', id]
const names = { staleTime: 5 * 60_000 }
// Refetched on every visit, since events are missed while no ops screen is open, and each minute, since time
// alone turns a ticket at risk.
const live = { staleTime: 0, refetchInterval: 60_000 }

/** Reads a list to its end. For lists that stay short: people, agencies, one ticket's conversation. */
async function all<T>(read: (page: { limit: number; cursor?: string }) => Promise<{ data?: Page<T> }>): Promise<T[]> {
  const items: T[] = []
  let cursor: string | undefined
  do {
    const { data } = await read({ limit: 200, cursor })
    items.push(...data!.items)
    cursor = data!.next_cursor ?? undefined
  } while (cursor)
  return items
}

/** One view of tickets. `finished` adds resolved and closed tickets to Browse's views (all, region, intent). */
export function useQueue(view: Queue, finished = false) {
  return useInfiniteQuery({
    queryKey: [...queueKey, view, ...(finished ? ['finished'] : [])],
    queryFn: async ({ pageParam }) => {
      const params = { path: { view }, query: { cursor: pageParam, ...(finished ? { finished } : {}) } }
      return (await api.GET('/api/v1/views/{view}', { params })).data!
    },
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    ...live,
  })
}

/** The agency's own tickets: the API never returns another agency's. Kept with the queues, so events refresh it. */
export const useAgencyTickets = () =>
  useInfiniteQuery({
    queryKey: [...queueKey, 'agency'],
    queryFn: async ({ pageParam }) => {
      const params = { query: { sort: '-updated_at' as const, cursor: pageParam } }
      return (await api.GET('/api/v1/tickets', { params })).data!
    },
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    ...live,
  })

export const useTicket = (id: string) =>
  useQuery({
    queryKey: ticketKey(id),
    queryFn: async () => (await api.GET('/api/v1/tickets/{ticket_id}', { params: { path: { ticket_id: id } } })).data!,
    ...live,
  })

export const useMessages = (id: string) =>
  useQuery({
    queryKey: [...ticketKey(id), 'messages'],
    queryFn: () =>
      all((query) => api.GET('/api/v1/tickets/{ticket_id}/messages', { params: { path: { ticket_id: id }, query } })),
    staleTime: 0,
  })

export const useRating = (id: string) =>
  useQuery({
    queryKey: [...ticketKey(id), 'rating'],
    queryFn: async () =>
      (await api.GET('/api/v1/tickets/{ticket_id}/rating', { params: { path: { ticket_id: id } } })).data ?? null,
    staleTime: 0,
  })

export function useRate(id: string) {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: (body: cases['schemas']['NewRating']) =>
      api.PUT('/api/v1/tickets/{ticket_id}/rating', { params: { path: { ticket_id: id } }, body }),
    onSuccess: () => refresh(id),
  })
}

export const useTimeline = (id: string) =>
  useQuery({
    queryKey: [...ticketKey(id), 'timeline'],
    queryFn: () =>
      all((query) => api.GET('/api/v1/tickets/{ticket_id}/timeline', { params: { path: { ticket_id: id }, query } })),
    staleTime: 0,
  })

export const useLinkedTickets = (id: string) =>
  useQuery({
    queryKey: [...ticketKey(id), 'linked'],
    queryFn: async () =>
      (await api.GET('/api/v1/tickets/{ticket_id}/linked', { params: { path: { ticket_id: id } } })).data!,
    staleTime: 0,
  })

export const useRoutingReason = (id: string) =>
  useQuery({
    queryKey: [...ticketKey(id), 'routing'],
    queryFn: async () =>
      (await api.GET('/api/v1/tickets/{ticket_id}/routing', { params: { path: { ticket_id: id } } })).data!,
    select: (decisions) => decisions.at(-1)?.reason_text,
    staleTime: 0,
  })

/** How many unfinished tickets each view of Browse holds, by view name. Kept with the queues, so events refresh it. */
export const useViewCounts = (finished = false) =>
  useQuery({
    queryKey: [...queueKey, 'counts', ...(finished ? ['finished'] : [])],
    queryFn: async () => (await api.GET('/api/v1/views', { params: { query: finished ? { finished } : {} } })).data!,
    select: (counts) => new Map(counts.map(({ view, count }) => [view, count])),
    ...live,
  })

export function useIntents() {
  const { data = [] } = useQuery({
    queryKey: ['ops', 'intents'],
    queryFn: async () => (await api.GET('/api/v1/intents')).data!,
    ...names,
  })
  return { intents: data, label: (code: string) => data.find((intent) => intent.code === code)?.label ?? code }
}

// Weaker guesses have no clear cue, or cues for several types (backend `cases/intents.py`, CLEAR).
const CLEAR = 0.4

/** The best guess for a text, or null when there is no clear one. */
export const useSuggestedIntent = (text: string) =>
  useQuery({
    queryKey: ['ops', 'suggest', text],
    queryFn: async () => (await api.POST('/api/v1/intents/suggest', { body: { text } })).data!,
    select: ([best]) => (best && best.code !== 'other' && best.confidence >= CLEAR ? best : null),
    enabled: text.length >= 10,
    retry: false,
  })

/** Turns ids into names, for staff. Shows the id itself until the names are loaded, or when one is unknown. */
export function useNames() {
  const agencies = useQuery({
    queryKey: ['ops', 'agencies'],
    queryFn: () => all((query) => api.GET('/api/v1/agencies', { params: { query } })),
    ...names,
  })
  const users = useQuery({
    queryKey: ['ops', 'users'],
    queryFn: () => all((query) => api.GET('/api/v1/users', { params: { query } })),
    ...names,
  })
  const { label } = useIntents()
  return {
    agency: (id: string) => agencies.data?.find((agency) => agency.id === id)?.name ?? id,
    user: (id: string) => users.data?.find((user) => user.id === id)?.display_name ?? id,
    intent: label,
  }
}

/** Colleagues who can take a ticket, with their presence. */
export function useStaff() {
  const users = useQuery({
    queryKey: ['ops', 'users'],
    queryFn: () => all((query) => api.GET('/api/v1/users', { params: { query } })),
    ...names,
  })
  const presence = useQuery({
    queryKey: ['ops', 'presence'],
    queryFn: async () => (await api.GET('/api/v1/presence')).data!,
    staleTime: 0,
  })
  return (users.data ?? [])
    .filter((user) => user.is_active && STAFF.includes(user.role))
    .map((user) => ({
      id: user.id,
      name: user.display_name,
      role: user.role,
      status: presence.data?.find((entry) => entry.user_id === user.id)?.status ?? 'offline',
    }))
}

function useRefresh() {
  const client = useQueryClient()
  return (id: string) =>
    Promise.all([
      client.invalidateQueries({ queryKey: queueKey }),
      client.invalidateQueries({ queryKey: ticketKey(id) }),
    ])
}

const BATCH_MS = 200

/**
 * Keeps the open screen current while other people and the assistant work. Events come in bursts, so they are
 * collected, and the next reload waits for the last one: reloading for each would cancel the reload before it.
 */
export function useLiveTickets() {
  const client = useQueryClient()
  const waiting = useRef(new Set<string>())
  const busy = useRef(false)
  const changed = async (event: { subject: string }) => {
    waiting.current.add(event.subject) // the ticket id
    if (busy.current) return
    busy.current = true
    while (waiting.current.size > 0) {
      await new Promise((resolve) => setTimeout(resolve, BATCH_MS))
      const ids = [...waiting.current]
      waiting.current.clear()
      await Promise.all([queueKey, ...ids.map(ticketKey)].map((queryKey) => client.invalidateQueries({ queryKey })))
    }
    busy.current = false
  }
  useSse('/api/v1/events/stream', {
    'cases.ticket.created': changed,
    'cases.ticket.updated': changed,
    'cases.ticket.assigned': changed,
    'cases.ticket.status_changed': changed,
    'cases.ticket.escalated': changed,
    'cases.message.added': changed,
    'sla.ticket.at_risk': changed,
    'sla.ticket.breached': changed,
  })
}

/** A refused change often means someone else was faster, so the ticket is read again either way. */
export function useSetStatus(id: string) {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: ({ to, reason }: { to: TicketStatus; reason?: string }) =>
      api.POST('/api/v1/tickets/{ticket_id}/status', { params: { path: { ticket_id: id } }, body: { to, reason } }),
    onSettled: () => refresh(id),
  })
}

export function useSetIntent(id: string) {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: (intent_code: IntentCode) =>
      api.PATCH('/api/v1/tickets/{ticket_id}', { params: { path: { ticket_id: id } }, body: { intent_code } }),
    onSettled: () => refresh(id),
  })
}

/** To a person, to whoever the routing rules choose, or back to triage. */
export function useReassign(id: string) {
  const refresh = useRefresh()
  const params = { path: { ticket_id: id } }
  return useMutation({
    mutationFn: async (to: { person: string } | 'rules' | 'triage') => {
      if (to === 'rules') await api.POST('/api/v1/tickets/{ticket_id}/route', { params })
      else if (to === 'triage') await api.POST('/api/v1/tickets/{ticket_id}/unassign', { params })
      else await api.POST('/api/v1/tickets/{ticket_id}/assign', { params, body: { assignee_id: to.person } })
    },
    onSettled: () => refresh(id),
  })
}

export function useEscalate(id: string) {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: async ({ key, reason, to }: { key: string; reason: string; to?: string }) => {
      const params = { path: { ticket_id: id }, header: { 'Idempotency-Key': key } }
      await api.POST('/api/v1/tickets/{ticket_id}/escalate', { params, body: { reason, to_user_id: to } })
    },
    onSettled: () => refresh(id),
  })
}

/** Unfinished tickets by deadline state. Kept with the queues, so events refresh it. */
export const useSlaSummary = () =>
  useQuery({
    queryKey: [...queueKey, 'sla-summary'],
    queryFn: async () => (await api.GET('/api/v1/sla/summary')).data!,
    ...live,
  })

// The API answers with made-up numbers under this id until an evaluation was run.
const PLACEHOLDER_RUN = 'eval_stub'

/** The assistant's latest evaluation, or null when there is none. */
export const useLatestEvaluation = () =>
  useQuery({
    queryKey: ['ops', 'evaluation'],
    queryFn: async () => {
      try {
        const found = (await api.GET('/api/v1/agent/evals/latest')).data!
        return found.run_id === PLACEHOLDER_RUN ? null : found
      } catch (error) {
        if (error instanceof ApiError && error.problem.status === 404) return null
        throw error
      }
    },
  })

/** Unfinished escalations, the ticket that is due first on top. Kept with the queues, so events refresh it. */
export const useEscalations = () =>
  useQuery({
    queryKey: [...queueKey, 'escalation-desk'],
    queryFn: async () => {
      const read = (state: 'open' | 'accepted') =>
        all((query) => api.GET('/api/v1/escalations', { params: { query: { ...query, state } } }))
      const found = (await Promise.all([read('open'), read('accepted')])).flat()
      const left = ({ ticket }: (typeof found)[number]) => ticket.sla.minutes_remaining ?? Infinity
      // Accepted between the two reads, an escalation would be listed twice.
      return [...new Map(found.map((item) => [item.id, item])).values()].sort((a, b) => left(a) - left(b) || 0)
    },
    ...live,
  })

const STEPS = {
  accept: '/api/v1/escalations/{escalation_id}/accept',
  resolve: '/api/v1/escalations/{escalation_id}/resolve',
  return: '/api/v1/escalations/{escalation_id}/return',
} as const

export function useMoveEscalation(ticketId: string, escalationId: string, step: keyof typeof STEPS) {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: async (note: string | undefined) => {
      await api.POST(STEPS[step], { params: { path: { escalation_id: escalationId } }, body: { note } })
    },
    onSettled: () => refresh(ticketId),
  })
}

export function useAssign(id: string) {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: (assignee_id: string) =>
      api.POST('/api/v1/tickets/{ticket_id}/assign', { params: { path: { ticket_id: id } }, body: { assignee_id } }),
    onSettled: () => refresh(id),
  })
}

export function useCreateTicket() {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: async ({ key, ...ticket }: NewTicket & { key: string }) => {
      const body = { ...ticket, created_via: 'portal' as const, attachment_document_ids: [], tags: [] }
      return (await api.POST('/api/v1/tickets', { params: { header: { 'Idempotency-Key': key } }, body })).data!
    },
    onSuccess: (ticket) => refresh(ticket.id),
  })
}

export function useSendMessage(id: string) {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: ({ key, kind, body }: { key: string; kind: MessageKind; body: string }) =>
      api.POST('/api/v1/tickets/{ticket_id}/messages', {
        params: { path: { ticket_id: id }, header: { 'Idempotency-Key': key } },
        body: { kind, body, attachment_document_ids: [] },
      }),
    onSuccess: () => refresh(id),
  })
}

/** This week's themes, the most frequent first. Read again when the job has sorted new tickets. */
export function useThemes() {
  const client = useQueryClient()
  useSse('/api/v1/events/stream', {
    'insights.themes.recomputed': () => void client.invalidateQueries({ queryKey: themesKey }),
  })
  return useQuery({
    queryKey: themesKey,
    queryFn: async () => (await api.GET('/api/v1/insights/themes')).data!,
    ...live,
  })
}

export const useThemeTickets = (id: string) =>
  useInfiniteQuery({
    queryKey: [...themesKey, id],
    queryFn: async ({ pageParam }) => {
      const params = { path: { theme_id: id }, query: { limit: 20, cursor: pageParam } }
      return (await api.GET('/api/v1/insights/themes/{theme_id}/tickets', { params })).data!
    },
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    staleTime: 0,
  })

/** Only starts the job: useThemes hears when it is done. */
export const useRecomputeThemes = () => useMutation({ mutationFn: () => api.POST('/api/v1/insights/recompute') })

export function useLinkProduct(id: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: insights['schemas']['NewProductLink']) =>
      api.POST('/api/v1/insights/themes/{theme_id}/product-link', { params: { path: { theme_id: id } }, body }),
    onSuccess: () => client.invalidateQueries({ queryKey: themesKey }),
  })
}

/** Downloads a file and returns its name. The browser saves it only once it has arrived completely. */
export const useExportTickets = () =>
  useMutation({
    mutationFn: async ({ format, filters }: { format: ExportFormat; filters: ExportFilters }) => {
      const options = { params: { query: filters }, parseAs: 'blob' as const }
      const { data } =
        format === 'csv'
          ? await api.GET('/api/v1/exports/tickets.csv', options)
          : await api.GET('/api/v1/exports/tickets.ndjson', options)
      const link = document.createElement('a')
      link.download = `opsdesk-tickets-${new Date().toISOString().slice(0, 10)}.${format}`
      link.href = URL.createObjectURL(data!)
      link.click()
      URL.revokeObjectURL(link.href)
      return link.download
    },
  })

/** How many charges wait for a manager. Only approvers can read the list, so others get nothing. */
export const usePendingApprovals = (enabled: boolean) =>
  useQuery({
    queryKey: ['ops', 'approvals-waiting'],
    enabled,
    queryFn: async () => {
      const page = (await api.GET('/api/v1/transactions/approvals', { params: { query: { limit: 50 } } })).data!
      return { count: page.items.length, more: Boolean(page.next_cursor) }
    },
    ...live,
  })
