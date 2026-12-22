import { useState } from 'react'
import { Link } from 'react-router'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, StatusPill } from '@/design'
import { type LinkedTicket, useLinkedTickets } from './api'
import { formatTime } from './format'
import { LoadError } from './parts'

const REASON: Record<LinkedTicket['link']['reason'], string> = {
  duplicate: 'Possible duplicate',
  same_booking: 'Same booking',
  case_group: 'Raised in the same message',
  same_agency_intent: 'Same type of request',
  manual: 'Linked by hand',
}
const FIRST = 5

/** Earlier and parallel contacts of the same agency, the strongest link first. Absent when there are none. */
export function LinkedTickets({ ticketId }: { ticketId: string }) {
  const linked = useLinkedTickets(ticketId)
  const [everything, setEverything] = useState(false)
  const links = linked.data ?? []
  if (!linked.isError && links.length === 0) return null

  return (
    <Card aria-labelledby="linked-tickets">
      <CardHeader>
        <CardTitle id="linked-tickets">Linked tickets</CardTitle>
      </CardHeader>
      <CardContent>
        {linked.isError ? (
          <LoadError error={linked.error} retry={() => void linked.refetch()} />
        ) : (
          <ul className="divide-y divide-line">
            {(everything ? links : links.slice(0, FIRST)).map(({ ticket, link }) => (
              <li key={ticket.id} className="space-y-1 py-3 first:pt-0 last:pb-0">
                <Link to={`/ops/tickets/${ticket.id}`} className="font-medium break-words hover:underline">
                  {ticket.title}
                </Link>
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
                  <span className="tabular-nums">{ticket.ticket_number}</span>
                  <StatusPill status={ticket.status} />
                  {link.reason === 'duplicate' ? (
                    <Badge tone="warning">{REASON[link.reason]}</Badge>
                  ) : (
                    <span>{REASON[link.reason]}</span>
                  )}
                </div>
                <p className="text-xs text-muted">Raised {formatTime(ticket.created_at)}</p>
              </li>
            ))}
          </ul>
        )}
        {!everything && links.length > FIRST && (
          <Button variant="secondary" size="sm" className="mt-3" onClick={() => setEverything(true)}>
            Show all {links.length}
          </Button>
        )}
      </CardContent>
    </Card>
  )
}
