import { formatMoney, type Money, type SlaState, type SourceRef, type TicketStatus } from '@/api/common'
import { Badge, type Tone } from './Badge'
import { cn } from './cn'

/** The only way to show an amount. Never compute or format money in a feature. */
export function MoneyText({ value, className }: { value: Money; className?: string }) {
  return <span className={cn('tabular-nums', className)}>{formatMoney(value)}</span>
}

const STATUS: Record<TicketStatus, { label: string; tone: Tone }> = {
  new: { label: 'New', tone: 'accent' },
  open: { label: 'Open', tone: 'accent' },
  pending: { label: 'Pending', tone: 'neutral' },
  escalated: { label: 'Escalated', tone: 'warn' },
  resolved: { label: 'Resolved', tone: 'ok' },
  closed: { label: 'Closed', tone: 'neutral' },
}

export function StatusPill({ status }: { status: TicketStatus }) {
  return <Badge tone={STATUS[status].tone}>{STATUS[status].label}</Badge>
}

function duration(minutes: number): string {
  const total = Math.abs(Math.round(minutes))
  const hours = Math.floor(total / 60)
  if (hours >= 48) return `${Math.floor(hours / 24)}d ${hours % 24}h`
  return hours > 0 ? `${hours}h ${total % 60}m` : `${total}m`
}

export function SlaChip({ state, minutesRemaining }: { state: SlaState; minutesRemaining?: number | null }) {
  const time = minutesRemaining == null ? null : duration(minutesRemaining)
  const view: Record<SlaState, { label: string; tone: Tone }> = {
    ok: { label: time ? `${time} left` : 'On track', tone: 'neutral' },
    at_risk: { label: time ? `At risk, ${time} left` : 'At risk', tone: 'warn' },
    breached: { label: time ? `Breached by ${time}` : 'Breached', tone: 'danger' },
    met: { label: 'Met', tone: 'ok' },
    paused: { label: 'Paused', tone: 'neutral' },
  }
  return <Badge tone={view[state].tone}>{view[state].label}</Badge>
}

// Contract section 11.3: systems of record rank above statements and the web.
const AUTHORITY: Record<SourceRef['kind'], Tone> = {
  opsdesk_ledger: 'ok',
  booking_system: 'ok',
  supplier_system: 'accent',
  flight_status: 'accent',
  official_advisory: 'accent',
  policy_kb: 'accent',
  case_history: 'neutral',
  uploaded_document: 'neutral',
  agency_statement: 'neutral',
  web: 'warn',
}

export function SourceChip({ source }: { source: SourceRef }) {
  const title = `${source.ref}, as of ${new Date(source.as_of).toLocaleString('en-IN')}`
  const chip = <Badge tone={AUTHORITY[source.kind]} title={title}>{source.label}</Badge>
  if (!source.url || !/^https?:/.test(source.url)) return chip
  return <a href={source.url} target="_blank" rel="noreferrer">{chip}</a>
}
