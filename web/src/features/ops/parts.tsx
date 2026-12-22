import type { ReactNode } from 'react'
import { CircleAlert } from 'lucide-react'
import { Badge, Button, Empty } from '@/design'
import type { Ticket } from './api'
import { formatHotelTime, hasPassed } from './format'

/** The design-system badge: P1 is loud, P3 and P4 stay plain. */
export { PriorityBadge } from '@/design'

const SOURCE: Record<Ticket['created_via'], string> = { assistant: 'Assistant', portal: 'Portal', ops: 'Operations', system: 'System' }

/** Tickets the assistant raised stand out: they come with its findings. */
export const RaisedVia = ({ via }: { via: Ticket['created_via'] }) =>
  via === 'assistant' ? <Badge tone="info">{SOURCE[via]}</Badge> : <span>{SOURCE[via]}</span>

export function FreeCancellation({ ticket }: { ticket: Ticket }) {
  if (!ticket.lcd_at) return <Empty label="No free-cancellation deadline recorded" />
  const ended = hasPassed(ticket.lcd_at)
  const at = formatHotelTime(ticket.lcd_at, ticket.hotel_timezone)
  return <span className={ended ? 'text-muted' : undefined}>{ended ? `Ended ${at}` : `Until ${at}`}</span>
}

export function LoadError({ error, retry }: { error: Error; retry: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-lg border border-danger-line bg-danger-soft px-4 py-3">
      <CircleAlert aria-hidden className="size-4 text-danger" />
      <p role="alert" className="flex-1 text-sm text-ink">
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
