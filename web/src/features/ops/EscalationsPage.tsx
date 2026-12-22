import { Link } from 'react-router'
import { Card, EmptyState, PageHeader, Skeleton, SlaChip, Table, TableCell, TableHead, TableRow } from '@/design'
import { useEscalations, useLiveTickets, useNames } from './api'
import { AcceptEscalation, escalationState } from './Escalation'
import { formatTime } from './format'
import { LoadError, PriorityBadge } from './parts'

const COLUMNS = ['Time left', 'Ticket', 'Priority', 'Reason', 'Agency', 'Escalated', 'State']

/** The escalation manager's queue: escalations nobody has finished, the ticket that is due first on top. */
export function EscalationsPage() {
  const queue = useEscalations()
  const names = useNames()
  useLiveTickets()

  return (
    <div className="space-y-4">
      <PageHeader title="Escalations" description="Tickets the desks handed over, the most urgent first." />
      {queue.isError && <LoadError error={queue.error} retry={() => void queue.refetch()} />}
      {queue.isPending && <Skeleton className="h-64" />}
      {queue.data?.length === 0 && (
        <EmptyState title="No open escalations">An escalated ticket appears here at once.</EmptyState>
      )}
      {queue.data && queue.data.length > 0 && (
        <Card>
          <Table aria-label="Escalations" stack>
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
              {queue.data.map(({ ticket, ...escalation }) => (
                <TableRow key={escalation.id}>
                  <TableCell label="Time left">
                    <SlaChip state={ticket.sla.state} minutesRemaining={ticket.sla.minutes_remaining} />
                  </TableCell>
                  <TableCell lead className="min-w-56">
                    <Link to={`/ops/tickets/${ticket.id}`} className="font-medium hover:text-accent hover:underline">
                      {ticket.title}
                    </Link>
                    <p className="text-xs text-muted tabular-nums">{ticket.ticket_number}</p>
                  </TableCell>
                  <TableCell label="Priority">
                    <PriorityBadge priority={ticket.priority} />
                  </TableCell>
                  <TableCell label="Reason" className="min-w-56 break-words max-md:basis-full">{escalation.reason}</TableCell>
                  <TableCell label="Agency">{names.agency(ticket.agency_id)}</TableCell>
                  <TableCell label="Escalated" className="whitespace-nowrap">
                    <p>From {escalation.from_user_id === 'system' ? 'the assistant' : names.user(escalation.from_user_id)}</p>
                    <p className="text-xs text-muted tabular-nums">{formatTime(escalation.created_at)}</p>
                  </TableCell>
                  <TableCell label="State" className="space-y-1 whitespace-nowrap">
                    <p>{escalationState(escalation, names.user)}</p>
                    {escalation.state === 'open' && (
                      <AcceptEscalation ticketId={ticket.id} escalationId={escalation.id} />
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </tbody>
          </Table>
        </Card>
      )}
    </div>
  )
}
