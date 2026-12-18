import { Link } from 'react-router'
import { Button, Card, EmptyState, Skeleton, SlaChip, StatusPill, Table, TableCell, TableHead, TableRow } from '@/design'
import { type Queue, type Ticket, useLiveTickets, useNames, useQueue } from './api'
import { formatTime } from './format'
import { FreeCancellation, LoadError, PriorityBadge, RaisedVia } from './parts'

const QUEUES: Record<Queue, { title: string; about: string; empty: string; hint: string }> = {
  triage: {
    title: 'Triage',
    about: 'Unfinished tickets that nobody has taken yet, newest first.',
    empty: 'Triage is clear',
    hint: 'New tickets appear here as soon as an agency or the assistant raises them.',
  },
  mine: {
    title: 'My queue',
    about: 'Unfinished tickets assigned to you, newest first.',
    empty: 'No tickets are assigned to you',
    hint: 'Open a ticket in Triage and choose “Assign to me”.',
  },
}

const COLUMNS = ['Time left', 'Ticket', 'Priority', 'Status', 'Request', 'Agency', 'Free cancellation', 'Raised']

export function QueuePage({ view }: { view: Queue }) {
  const { title, about, empty, hint } = QUEUES[view]
  const queue = useQueue(view)
  useLiveTickets()
  const tickets = queue.data?.pages.flatMap((page) => page.items)

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold">{title}</h1>
        <p className="text-sm text-muted">{about}</p>
      </div>
      {queue.isError && <LoadError error={queue.error} retry={() => void queue.refetch()} />}
      {queue.isPending && <Skeleton className="h-64" />}
      {tickets?.length === 0 && !queue.isError && <EmptyState title={empty}>{hint}</EmptyState>}
      {tickets && tickets.length > 0 && <TicketTable tickets={tickets} label={title} />}
      {queue.hasNextPage && (
        <Button variant="secondary" disabled={queue.isFetchingNextPage} onClick={() => void queue.fetchNextPage()}>
          Show more
        </Button>
      )}
    </div>
  )
}

function TicketTable({ tickets, label }: { tickets: Ticket[]; label: string }) {
  const names = useNames()
  return (
    <Card>
      <Table aria-label={label}>
        <thead>
          <tr>
            {COLUMNS.map((column) => (
              <TableHead key={column} className="whitespace-nowrap">
                {column}
              </TableHead>
            ))}
          </tr>
        </thead>
        <tbody>
          {tickets.map((ticket) => (
            <TableRow key={ticket.id}>
              <TableCell>
                <SlaChip state={ticket.sla.state} minutesRemaining={ticket.sla.minutes_remaining} />
              </TableCell>
              <TableCell className="min-w-64">
                <Link to={`/ops/tickets/${ticket.id}`} className="font-medium hover:text-accent hover:underline">
                  {ticket.title}
                </Link>
                <p className="text-xs text-muted tabular-nums">
                  {ticket.ticket_number}
                  {ticket.booking_ref && <span className="ml-3">{ticket.booking_ref}</span>}
                </p>
              </TableCell>
              <TableCell>
                <PriorityBadge priority={ticket.priority} />
              </TableCell>
              <TableCell>
                <StatusPill status={ticket.status} />
              </TableCell>
              <TableCell>{ticket.intent_code ? names.intent(ticket.intent_code) : 'Not set'}</TableCell>
              <TableCell>{names.agency(ticket.agency_id)}</TableCell>
              <TableCell>
                <FreeCancellation ticket={ticket} />
              </TableCell>
              <TableCell className="whitespace-nowrap">
                <RaisedVia via={ticket.created_via} />
                <p className="text-xs text-muted tabular-nums">{formatTime(ticket.created_at)}</p>
              </TableCell>
            </TableRow>
          ))}
        </tbody>
      </Table>
    </Card>
  )
}
