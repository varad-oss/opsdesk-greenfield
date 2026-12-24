import { useQueries, useQuery } from '@tanstack/react-query'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { api } from '@/api/client'
import type { components as agent } from '@/api/generated/agent'
import type { components as cases } from '@/api/generated/cases'
import type { components as supply } from '@/api/generated/supply'
import type { components as travel } from '@/api/generated/travel'
import { getSession, onSessionChange } from '@/api/session'

export type Refund = travel['schemas']['Refund']
export type Advisory = travel['schemas']['Advisory']
export type Booking = travel['schemas']['Booking']
export type Ticket = cases['schemas']['Ticket']
export type Session = agent['schemas']['AgentSession']
export type Thread = supply['schemas']['SideConversation']
export type Stay = supply['schemas']['SupplierStay']

/** Cache keys carry the signed-in user, so one person's data never shows for the next. */
function useWho() {
  return useSyncExternalStore(onSessionChange, getSession)?.principal.user_id ?? 'anonymous'
}

/** The current time, refreshed every minute: enough for due dates and check-in windows. */
export function useNow() {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 60_000)
    return () => window.clearInterval(timer)
  }, [])
  return now
}

export const UNFINISHED: Ticket['status'][] = ['new', 'open', 'pending', 'escalated']
const TICKET_PAGE = 100

export function useRefunds() {
  const who = useWho()
  return useQuery({
    queryKey: ['portal', who, 'refunds'],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/travel/refunds', { signal })).data ?? [],
  })
}

export function useAdvisories() {
  const who = useWho()
  return useQuery({
    queryKey: ['portal', who, 'advisories'],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/travel/advisories', { signal })).data ?? [],
  })
}

export function useBookings() {
  const who = useWho()
  return useQuery({
    queryKey: ['portal', who, 'bookings'],
    queryFn: async ({ signal }) =>
      (await api.GET('/api/v1/travel/bookings', { params: { query: { limit: 100 } }, signal })).data?.items ?? [],
  })
}

/** The latest tickets, newest update first; `more` says the agency has more than one page. */
export function useRecentTickets() {
  const who = useWho()
  return useQuery({
    queryKey: ['portal', who, 'tickets'],
    queryFn: async ({ signal }) => {
      const page = (
        await api.GET('/api/v1/tickets', { params: { query: { limit: TICKET_PAGE, sort: '-updated_at' } }, signal })
      ).data
      return { items: page?.items ?? [], more: Boolean(page?.next_cursor) }
    },
  })
}

export function useAssistantSessions() {
  const who = useWho()
  return useQuery({
    queryKey: ['portal', who, 'assistant-sessions'],
    queryFn: async ({ signal }) =>
      (await api.GET('/api/v1/assist/sessions', { params: { query: { limit: 50 } }, signal })).data?.items ?? [],
  })
}

/** The opening message of each conversation, so a waiting one can be named by what the agency asked. */
export function useOpeningMessages(sessionIds: string[]) {
  const who = useWho()
  return useQueries({
    queries: sessionIds.map((id) => ({
      queryKey: ['portal', who, 'assistant-session', id],
      queryFn: async ({ signal }: { signal: AbortSignal }) => {
        const view = (await api.GET('/api/v1/assist/sessions/{session_id}', { params: { path: { session_id: id } }, signal }))
          .data
        return view?.messages?.find((message) => message.role === 'user')?.content ?? null
      },
      staleTime: 5 * 60_000,
    })),
  })
}

export function useSupplierStays() {
  const who = useWho()
  return useQuery({
    queryKey: ['portal', who, 'supplier-stays'],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/supplier-portal/stays', { signal })).data ?? [],
  })
}

/** Today in the hotel's local calendar terms: stays are whole days, so compare dates, not times. */
export const today = (now: number) => new Intl.DateTimeFormat('en-CA').format(now)

export function useSupplierThreads() {
  const who = useWho()
  return useQuery({
    queryKey: ['portal', who, 'supplier-threads'],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/supplier-portal/inbox', { signal })).data ?? [],
  })
}

/** A refund still moving whose expected date has passed. */
export function isOverdue(refund: Refund, now: number) {
  if (refund.status === 'completed' || refund.status === 'failed' || !refund.expected_by) return false
  return new Date(refund.expected_by).getTime() < now
}

/** Bookings whose hotel sits in the alert's region and that have not checked out. */
export function bookingsTouchedBy(advisory: Advisory, bookings: Booking[]) {
  return bookings.filter(
    (booking) =>
      booking.status !== 'cancelled' &&
      booking.items.some((item) => item.hotel?.region === advisory.region && item.status !== 'cancelled'),
  )
}

export const formatDay = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : 'Not set'
