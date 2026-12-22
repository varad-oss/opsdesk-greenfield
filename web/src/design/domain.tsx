import { AlarmClock, CircleAlert, Clock, Copy, Pause } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { formatMoney, type Money, type SlaState, type SourceRef, type TicketStatus } from '@/api/common'
import { Badge, type Tone } from './Badge'
import { cn } from './cn'

/** The only way to show an amount. Never compute or format money in a feature. */
export function MoneyText({ value, className }: { value: Money; className?: string }) {
  return <span className={cn('tabular-nums', className)}>{formatMoney(value)}</span>
}

const STATUS: Record<TicketStatus, { label: string; tone: Tone }> = {
  new: { label: 'New', tone: 'info' },
  open: { label: 'Open', tone: 'info' },
  pending: { label: 'Pending', tone: 'neutral' },
  escalated: { label: 'Escalated', tone: 'warning' },
  resolved: { label: 'Resolved', tone: 'success' },
  closed: { label: 'Closed', tone: 'neutral' },
}

export function StatusBadge({ status }: { status: TicketStatus }) {
  return <Badge tone={STATUS[status].tone}>{STATUS[status].label}</Badge>
}
/** @deprecated Use StatusBadge. */
export const StatusPill = StatusBadge

export type Priority = 'p1' | 'p2' | 'p3' | 'p4'

/** P1 is loud, P2 is marked, P3 and P4 are plain text. */
export function PriorityBadge({ priority }: { priority: Priority }) {
  const label = priority.toUpperCase()
  if (priority === 'p1')
    return (
      <Badge tone="dangerSolid" aria-label="Priority 1">
        <CircleAlert aria-hidden />
        {label}
      </Badge>
    )
  if (priority === 'p2')
    return (
      <Badge tone="warning" className="bg-surface" aria-label="Priority 2">
        {label}
      </Badge>
    )
  return (
    <span className="text-xs font-medium text-muted" aria-label={`Priority ${priority.slice(1)}`}>
      {label}
    </span>
  )
}

export function duration(minutes: number): string {
  const total = Math.abs(Math.round(minutes))
  const hours = Math.floor(total / 60)
  if (hours >= 48) return `${Math.floor(hours / 24)}d ${hours % 24}h`
  return hours > 0 ? `${hours}h ${total % 60}m` : `${total}m`
}

/**
 * Time left on a ticket, the way a departure board shows it: past due is solid red,
 * at risk is amber, on track is plain text. The state is always in the text, never colour alone.
 */
export function SlaChip({ state, minutesRemaining }: { state: SlaState; minutesRemaining?: number | null }) {
  const time = minutesRemaining == null ? null : duration(minutesRemaining)
  switch (state) {
    case 'breached':
      return (
        <Badge tone="dangerSolid">
          <AlarmClock aria-hidden />
          {time ? `Past due ${time}` : 'Past due'}
        </Badge>
      )
    case 'at_risk':
      return (
        <Badge tone="warning">
          <Clock aria-hidden />
          {time ? `At risk, ${time} left` : 'At risk'}
        </Badge>
      )
    case 'met':
      return <Badge tone="success">Met</Badge>
    case 'paused':
      return (
        <span className="inline-flex items-center gap-1 text-xs font-medium text-muted">
          <Pause aria-hidden className="size-3" />
          Paused
        </span>
      )
    default:
      return <span className="text-xs font-medium text-muted tabular-nums">{time ? `${time} left` : 'On track'}</span>
  }
}

// Contract section 11.3: systems of record rank above statements and the web.
const AUTHORITY: Record<SourceRef['kind'], Tone> = {
  opsdesk_ledger: 'success',
  booking_system: 'success',
  supplier_system: 'info',
  flight_status: 'info',
  official_advisory: 'info',
  policy_kb: 'info',
  case_history: 'neutral',
  uploaded_document: 'neutral',
  agency_statement: 'neutral',
  web: 'warning',
}

export function SourceChip({ source }: { source: SourceRef }) {
  const title = `${source.ref}, as of ${new Date(source.as_of).toLocaleString('en-IN')}`
  const chip = (
    <Badge tone={AUTHORITY[source.kind]} title={title}>
      {source.label}
    </Badge>
  )
  if (!source.url || !/^https?:/.test(source.url)) return chip
  return (
    <a href={source.url} target="_blank" rel="noreferrer">
      {chip}
    </a>
  )
}

/**
 * A human reference (OD-11040, TBOH-418230, Quote e02983f7) in mono, with a copy button.
 * Never pass a database ID here: references are what people read out on the phone.
 */
export function EntityRef({ children, copy = true, className }: { children: string; copy?: boolean; className?: string }) {
  const [copied, setCopied] = useState(false)
  const text = (
    <span className="font-mono text-meta leading-none tracking-tight text-ink/80 tabular-nums">{children}</span>
  )
  if (!copy) return <span className={cn('inline-flex items-center', className)}>{text}</span>
  return (
    <span className={cn('group/ref inline-flex items-center gap-1', className)}>
      {text}
      <button
        type="button"
        onClick={(event) => {
          event.preventDefault()
          event.stopPropagation()
          void navigator.clipboard?.writeText(children).then(() => {
            setCopied(true)
            setTimeout(() => setCopied(false), 1500)
          })
        }}
        className="rounded p-0.5 text-muted opacity-60 transition-opacity duration-150 group-hover/ref:opacity-100 hover:text-ink focus-visible:opacity-100"
        aria-label={copied ? `Copied ${children}` : `Copy ${children}`}
      >
        <Copy aria-hidden className="size-3" />
      </button>
    </span>
  )
}

/** An empty value: a muted dash that still says what is missing to screen readers and on hover. */
export function Empty({ label = 'Not recorded' }: { label?: string }) {
  return (
    <span className="text-muted" title={label}>
      <span aria-hidden>—</span>
      <span className="sr-only">{label}</span>
    </span>
  )
}

/** Shows `value`, or an Empty dash when there is nothing to show. */
export function OrEmpty({ value, label }: { value: ReactNode; label?: string }) {
  return value === null || value === undefined || value === '' ? <Empty label={label} /> : <>{value}</>
}
