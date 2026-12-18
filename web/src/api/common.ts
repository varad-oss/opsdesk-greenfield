// Shared DTOs (contract sections 5.1, 6.1 and 8.1), used by every feature.

export type Money = { amount_minor: number; currency: 'INR' }
export type Page<T> = { items: T[]; next_cursor?: string | null }

export type Problem = {
  type: string
  title: string
  status: number
  detail: string
  instance: string
  code: string
  trace_id: string
  errors?: { field: string; message: string }[]
}

export type Role =
  | 'agency_user'
  | 'ops_agent'
  | 'escalation_manager'
  | 'ops_lead'
  | 'admin'
  | 'supplier'
  | 'system'

export type Principal = {
  user_id: string | null
  role: Role
  agency_id: string | null
  supplier_id: string | null
  region: string | null
  display_name: string
  acting_as: 'human' | 'ai_agent'
}

export type SourceRef = {
  kind:
    | 'opsdesk_ledger'
    | 'booking_system'
    | 'supplier_system'
    | 'flight_status'
    | 'official_advisory'
    | 'policy_kb'
    | 'case_history'
    | 'uploaded_document'
    | 'agency_statement'
    | 'web'
  ref: string
  label: string
  as_of: string
  url?: string | null
}

export type TicketStatus = 'new' | 'open' | 'pending' | 'escalated' | 'resolved' | 'closed'
export type SlaState = 'ok' | 'at_risk' | 'breached' | 'met' | 'paused'

const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' })

export const formatMoney = (money: Money): string => inr.format(money.amount_minor / 100)
