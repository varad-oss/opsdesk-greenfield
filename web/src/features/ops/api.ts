import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, useSse } from '@/api/client'
import type { Page, TicketStatus } from '@/api/common'
import { STAFF } from '@/app/routes'
import type { components as cases } from '@/api/generated/cases'

export type Ticket = cases['schemas']['Ticket']
export type TicketMessage = cases['schemas']['TicketMessage']
export type LinkedTicket = cases['schemas']['LinkedTicket']
export type MessageKind = Exclude<TicketMessage['kind'], 'system'>

export type NewTicket = Omit<cases['schemas']['CreateTicket'], 'attachment_document_ids' | 'created_via' | 'tags'>
export type IntentCode = NonNullable<NewTicket['intent_code']>

export type Queue = 'triage' | 'mine' | 'at_risk' | `region:${string}` | `intent:${string}`

const queueKey = ['ops', 'queue']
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

export function useQueue(view: Queue) {
  return useInfiniteQuery({
    queryKey: [...queueKey, view],
    queryFn: async ({ pageParam }) => {
      const params = { path: { view }, query: { cursor: pageParam } }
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

/** Keeps the open screen current while other people and the assistant work. */
export function useLiveTickets() {
  const refresh = useRefresh()
  const changed = (event: { subject: string }) => void refresh(event.subject) // the subject is the ticket id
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
