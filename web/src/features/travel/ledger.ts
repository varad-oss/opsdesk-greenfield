import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { api } from '@/api/client'
import type { components } from '@/api/generated/transactions'
import { getSession, onSessionChange } from '@/api/session'

type Schema = components['schemas']
export type Quote = Schema['Quote']
export type Operation = Schema['Operation']
export type Approval = Schema['ApprovalView']
export type Decision = Schema['ConsentInput']['decision']

export function useOperator() {
  const user = useSyncExternalStore(onSessionChange, getSession)?.principal
  const manager = user?.role === 'escalation_manager' || user?.role === 'ops_lead'
  const human = user?.acting_as === 'human'
  return {
    userId: user?.user_id,
    canRead: manager || user?.role === 'ops_agent' || user?.role === 'admin',
    canApprove: human && manager,
    canAct: human && (manager || user?.role === 'ops_agent'),
    scope: [user?.user_id, user?.role, user?.agency_id, user?.acting_as],
  }
}

export function useClock() {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])
  return now
}

export function useOperations(ticketId: string) {
  const { scope, userId, canRead } = useOperator()
  return useInfiniteQuery({
    queryKey: ['travel', ...scope, 'operations', ticketId],
    enabled: canRead && !!userId && !!ticketId,
    initialPageParam: null as string | null,
    queryFn: async ({ signal, pageParam }) => (await api.GET('/api/v1/transactions/operations', {
      params: { query: { ticket_id: ticketId, limit: 20, cursor: pageParam } }, signal,
    })).data!,
    getNextPageParam: page => page.next_cursor,
    refetchInterval: query => query.state.data?.pages.some(page =>
      page.items.some(op => op.state === 'submitted' || op.state === 'executing')) ? 3000 : 15000,
  })
}

export function useApprovals() {
  const { scope, canApprove } = useOperator()
  return useInfiniteQuery({
    queryKey: ['travel', ...scope, 'approvals'],
    enabled: canApprove,
    initialPageParam: null as string | null,
    queryFn: async ({ signal, pageParam }) => (await api.GET('/api/v1/transactions/approvals', {
      params: { query: { limit: 20, cursor: pageParam } }, signal,
    })).data!,
    getNextPageParam: page => page.next_cursor,
    refetchInterval: 15000,
  })
}

export function useLedgerAction<T>(mutationFn: (input: T) => Promise<unknown>) {
  const client = useQueryClient()
  return useMutation({
    mutationFn,
    retry: false,
    // Never queue an offline booking change for later submission.
    networkMode: 'always',
    onSettled: async () => {
      await Promise.all(['travel', 'ops'].map(key => client.invalidateQueries({ queryKey: [key] })))
    },
  })
}

export async function getQuote(body: Schema['QuoteInput']) {
  return (await api.POST('/api/v1/transactions/quotes', { body })).data!
}

export function openQuote(ticketId: string, quote: Quote) {
  return api.POST('/api/v1/transactions/operations', {
    params: { header: { 'Idempotency-Key': 'open-' + quote.id } },
    body: { ticket_id: ticketId, quote_id: quote.id },
  })
}

export type Action = 'execute' | 'verify' | 'withdraw' | 'requote' | { decision: Decision; evidence: string }

export function updateOperation(op: Operation, action: Action) {
  const path = { operation_id: op.id }
  const query = { expected_hash: op.quote.quote_hash }
  // The provider requires the same key on retry, including after a reload, and a new key after requoting.
  const key = op.id + '-' + op.quote.id
  switch (action) {
    case 'execute':
      return api.POST('/api/v1/transactions/operations/{operation_id}/execute', {
        params: { path, query, header: { 'Idempotency-Key': 'execute-' + key } },
      })
    case 'verify':
      return api.POST('/api/v1/transactions/operations/{operation_id}/verify', { params: { path } })
    case 'withdraw':
      return api.POST('/api/v1/transactions/operations/{operation_id}/withdraw', { params: { path, query } })
    case 'requote':
      return api.POST('/api/v1/transactions/operations/{operation_id}/requote', { params: { path, query } })
    default: {
      const { charge, waiver_applied } = op.quote.breakdown
      const conditions: Schema['LedgerCondition'][] = []
      if (action.decision === 'approved') {
        conditions.push({ type: 'max_charge', value: charge })
        if (waiver_applied) conditions.push({ type: 'waiver_approved', value: waiver_applied })
      }
      return api.POST('/api/v1/transactions/operations/{operation_id}/consent', {
        params: { path, header: { 'Idempotency-Key': action.decision + '-' + key } },
        body: {
          quote_hash: op.quote.quote_hash, decision: action.decision, conditions,
          channel: 'ops_console', evidence_message_id: action.evidence.trim() || undefined,
        },
      })
    }
  }
}

export function decide(approvalId: string, decision: 'approve' | 'reject', note: string) {
  const options = { params: { path: { approval_id: approvalId } }, body: { note: note.trim() } }
  return decision === 'approve'
    ? api.POST('/api/v1/transactions/approvals/{approval_id}/approve', options)
    : api.POST('/api/v1/transactions/approvals/{approval_id}/reject', options)
}
