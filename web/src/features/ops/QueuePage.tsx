import { Link } from 'react-router'
import { Button, Card, EmptyState, PageHeader, Skeleton, SlaChip, StatusPill, Table, TableCell, TableHead, TableRow } from '@/design'
import { type Queue, type Ticket, useLiveTickets, useNames, useQueue } from './api'
import { formatTime } from './format'
import { FreeCancellation, LoadError, PriorityBadge, RaisedVia } from './parts'

type Screen = 'triage' | 'mine' | 'at_risk'
const QUEUES: Record<Screen, { title: string; about: string; empty: string; hint: string }> = {
  triage: {
    title: 'Triage',
    about: 'Unfinished tickets that nobody has yet, newest first.',
    empty: 'Triage is clear',
    hint: 'A new ticket waits here until it goes to someone. Tickets nobody could take stay here.',
  },
  mine: {
    title: 'My queue',
    about: 'Unfinished tickets assigned to you, newest first.',
    empty: 'No tickets are assigned to you',
    hint: 'New tickets come to you while you are online, or open one in Triage and choose “Assign to me”.',
  },
  at_risk: {
    title: 'At risk',
    about: 'Unfinished tickets that are late or close to it, the most urgent first, whoever has them.',
    empty: 'Nothing is at risk',
    hint: 'A ticket appears here when a quarter of its time is left, or one hour if that is more.',
  },
}

const COLUMNS = ['Time left', 'Ticket', 'Priority', 'Status', 'Request', 'Agency', 'Free cancellation', 'Raised']

export function QueuePage({ view }: { view: Screen }) {
  const { title, about, empty, hint } = QUEUES[view]
  return (
    <div className="space-y-4">
      <PageHeader title={title} description={about} />
      <TicketList view={view} label={title} empty={empty} hint={hint} owner={view === 'at_risk'} />
    </div>
  )
}

type ListProps = { view: Queue; label: string; empty: string; hint: string; owner?: boolean }

/** One queue, kept current while it is open. `owner` adds who has each ticket. */
export function TicketList({ view, label, empty, hint, owner }: ListProps) {
  const queue = useQueue(view)
  useLiveTickets()
  const tickets = queue.data?.pages.flatMap((page) => page.items)

  return (
    <>
      {queue.isError && <LoadError error={queue.error} retry={() => void queue.refetch()} />}
      {queue.isPending && <Skeleton className="h-64" />}
      {tickets?.length === 0 && !queue.isError && <EmptyState title={empty}>{hint}</EmptyState>}
      {tickets && tickets.length > 0 && <TicketTable tickets={tickets} label={label} owner={owner} />}
      {queue.hasNextPage && (
        <Button variant="secondary" disabled={queue.isFetchingNextPage} onClick={() => void queue.fetchNextPage()}>
          Show more
        </Button>
      )}
    </>
  )
}

function TicketTable({ tickets, label, owner }: { tickets: Ticket[]; label: string; owner?: boolean }) {
  const names = useNames()
  return (
    <Card>
      <Table aria-label={label} stack>
        <thead>
          <tr>
            {(owner ? [...COLUMNS, 'Assigned to'] : COLUMNS).map((column) => (
              <TableHead key={column} className="whitespace-nowrap">
                {column}
              </TableHead>
            ))}
          </tr>
        </thead>
        <tbody>
          {tickets.map((ticket) => (
            <TableRow key={ticket.id}>
              <TableCell label="Time left">
                <SlaChip state={ticket.sla.state} minutesRemaining={ticket.sla.minutes_remaining} />
              </TableCell>
              <TableCell lead className="min-w-64">
                <Link to={`/ops/tickets/${ticket.id}`} className="font-medium hover:text-accent hover:underline">
                  {ticket.title}
                </Link>
                <p className="text-xs text-muted tabular-nums">
                  {ticket.ticket_number}
                  {ticket.booking_ref && <span className="ml-3">{ticket.booking_ref}</span>}
                </p>
              </TableCell>
              <TableCell label="Priority">
                <PriorityBadge priority={ticket.priority} />
              </TableCell>
              <TableCell label="Status">
                <StatusPill status={ticket.status} />
              </TableCell>
              <TableCell label="Request">{ticket.intent_code ? names.intent(ticket.intent_code) : 'Not set'}</TableCell>
              <TableCell label="Agency">{names.agency(ticket.agency_id)}</TableCell>
              <TableCell label="Free cancellation">
                <FreeCancellation ticket={ticket} />
              </TableCell>
              <TableCell label="Raised" className="whitespace-nowrap">
                <RaisedVia via={ticket.created_via} />
                <p className="text-xs text-muted tabular-nums">{formatTime(ticket.created_at)}</p>
              </TableCell>
              {owner && <TableCell label="Assigned to">{ticket.assignee_id ? names.user(ticket.assignee_id) : 'Nobody yet'}</TableCell>}
            </TableRow>
          ))}
        </tbody>
      </Table>
    </Card>
  )
}
