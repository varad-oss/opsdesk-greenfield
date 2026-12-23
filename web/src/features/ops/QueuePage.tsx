import { CircleCheck } from 'lucide-react'
import { Link } from 'react-router'
import {
  Avatar,
  Button,
  Empty,
  EmptyState,
  PageContainer,
  PageHeader,
  Panel,
  Skeleton,
  SlaChip,
  StatusBadge,
  Table,
  TableCell,
  TableHead,
  TableRow,
} from '@/design'
import { type Queue, type Ticket, useLiveTickets, useNames, useQueue } from './api'
import { formatAgo, formatTime } from './format'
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

const COLUMNS = ['Time left', 'Ticket', 'Priority', 'Status', 'Request', 'Free cancellation', 'Raised']

export function QueuePage({ view }: { view: Screen }) {
  const { title, about, empty, hint } = QUEUES[view]
  return (
    <PageContainer>
      <PageHeader title={title} description={about} />
      <TicketList view={view} label={title} empty={empty} hint={hint} owner={view === 'at_risk'} />
    </PageContainer>
  )
}

type ListProps = { view: Queue; label: string; empty: string; hint: string; owner?: boolean; finished?: boolean }

/** One queue, kept current while it is open. `owner` adds who has each ticket. */
export function TicketList({ view, label, empty, hint, owner, finished }: ListProps) {
  const queue = useQueue(view, finished)
  useLiveTickets()
  const tickets = queue.data?.pages.flatMap((page) => page.items)

  return (
    <div className="space-y-4">
      {queue.isError && <LoadError error={queue.error} retry={() => void queue.refetch()} />}
      {queue.isPending && <Skeleton className="h-64" />}
      {tickets?.length === 0 && !queue.isError && (
        <Panel>
          <EmptyState icon={CircleCheck} title={empty}>
            {hint}
          </EmptyState>
        </Panel>
      )}
      {tickets && tickets.length > 0 && (
        <>
          <Summary tickets={tickets} more={queue.hasNextPage} />
          <TicketTable tickets={tickets} label={label} owner={owner} />
        </>
      )}
      {queue.hasNextPage && (
        <Button variant="secondary" disabled={queue.isFetchingNextPage} onClick={() => void queue.fetchNextPage()}>
          Show more
        </Button>
      )}
    </div>
  )
}

/** One line over the table: how many, and how many are late, so the lead does not have to count. */
function Summary({ tickets, more }: { tickets: Ticket[]; more: boolean }) {
  const late = tickets.filter((ticket) => ticket.sla.state === 'breached').length
  const close = tickets.filter((ticket) => ticket.sla.state === 'at_risk').length
  const parts = [
    `${tickets.length}${more ? '+' : ''} ${tickets.length === 1 ? 'ticket' : 'tickets'}`,
    late > 0 && `${late} past due`,
    close > 0 && `${close} at risk`,
  ].filter(Boolean)
  return <p className="text-sm text-muted tabular-nums">{parts.join(' · ')}</p>
}

function TicketTable({ tickets, label, owner }: { tickets: Ticket[]; label: string; owner?: boolean }) {
  const names = useNames()
  return (
    <Panel className="overflow-hidden">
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
            <TableRow key={ticket.id} className="relative">
              <TableCell className="w-44">
                {ticket.sla.state === 'breached' && (
                  <span aria-hidden className="absolute inset-y-0 left-0 w-[3px] bg-danger" />
                )}
                <SlaChip state={ticket.sla.state} minutesRemaining={ticket.sla.minutes_remaining} />
              </TableCell>
              <TableCell lead className="min-w-72">
                <Link
                  to={`/ops/tickets/${ticket.id}`}
                  className="font-medium after:absolute after:inset-0 hover:text-accent focus-visible:outline-none"
                >
                  {ticket.title}
                </Link>
                <p className="mt-0.5 text-meta text-muted">
                  <span className="tabular-nums">{ticket.ticket_number}</span>
                  {ticket.booking_ref && <span className="tabular-nums"> · {ticket.booking_ref}</span>}
                  <span> · {names.agency(ticket.agency_id)}</span>
                </p>
              </TableCell>
              <TableCell>
                <PriorityBadge priority={ticket.priority} />
              </TableCell>
              <TableCell>
                <StatusBadge status={ticket.status} />
              </TableCell>
              <TableCell label="Request">
                {ticket.intent_code ? names.intent(ticket.intent_code) : <Empty label="Request type not set" />}
              </TableCell>
              <TableCell label="Free cancellation" className="text-meta max-md:hidden">
                <FreeCancellation ticket={ticket} />
              </TableCell>
              <TableCell label="Raised" className="whitespace-nowrap max-md:hidden">
                <RaisedVia via={ticket.created_via} />
                <p className="text-xs text-muted tabular-nums" title={formatTime(ticket.created_at)}>
                  {formatAgo(ticket.created_at)}
                </p>
              </TableCell>
              {owner && (
                <TableCell label="Assigned to" className="whitespace-nowrap">
                  {ticket.assignee_id ? (
                    <span className="flex items-center gap-2">
                      <Avatar name={names.user(ticket.assignee_id)} size="sm" />
                      {names.user(ticket.assignee_id)}
                    </span>
                  ) : (
                    <span className="text-muted">Nobody yet</span>
                  )}
                </TableCell>
              )}
            </TableRow>
          ))}
        </tbody>
      </Table>
    </Panel>
  )
}
