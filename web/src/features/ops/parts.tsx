import type { ReactNode } from 'react'
import { Badge, Button, type Tone } from '@/design'
import type { Ticket } from './api'
import { formatHotelTime, hasPassed } from './format'

const PRIORITY: Record<Ticket['priority'], Tone> = { p1: 'danger', p2: 'warn', p3: 'neutral', p4: 'neutral' }

export const PriorityBadge = ({ priority }: { priority: Ticket['priority'] }) => (
  <Badge tone={PRIORITY[priority]}>{priority.toUpperCase()}</Badge>
)

const SOURCE: Record<Ticket['created_via'], string> = { assistant: 'Assistant', portal: 'Portal', ops: 'Ops', system: 'System' }

/** Tickets the assistant raised stand out: they come with its findings. */
export const RaisedVia = ({ via }: { via: Ticket['created_via'] }) =>
  via === 'assistant' ? <Badge tone="accent">{SOURCE[via]}</Badge> : <span>{SOURCE[via]}</span>

export function FreeCancellation({ ticket }: { ticket: Ticket }) {
  if (!ticket.lcd_at) return <span className="text-muted">None recorded</span>
  const ended = hasPassed(ticket.lcd_at)
  const at = formatHotelTime(ticket.lcd_at, ticket.hotel_timezone)
  return <span className={ended ? 'text-muted' : undefined}>{ended ? `Ended ${at}` : `Until ${at}`}</span>
}

export function LoadError({ error, retry }: { error: Error; retry: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border border-line bg-surface p-4">
      <p role="alert" className="text-sm text-danger">
        {error.message}
      </p>
      <Button variant="secondary" size="sm" onClick={retry}>
        Try again
      </Button>
    </div>
  )
}

/** One line of a details list (`dl` with two grid columns). */
export const Fact = ({ label, children }: { label: string; children: ReactNode }) => (
  <>
    <dt className="text-muted">{label}</dt>
    <dd className="break-words tabular-nums">{children}</dd>
  </>
)
