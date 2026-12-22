import { Link } from 'react-router'
import { Button, Card, EmptyState, PageHeader, Skeleton, StatusPill, Table, TableCell, TableHead, TableRow } from '@/design'
import { useAgencyTickets, useIntents, useLiveTickets } from './api'
import { formatTime } from './format'
import { NewTicket } from './NewTicket'
import { LoadError } from './parts'

const COLUMNS = ['Ticket', 'Status', 'Type of request', 'Booking', 'Last update']

export function AgencyTicketsPage() {
  const list = useAgencyTickets()
  const { label } = useIntents()
  useLiveTickets()
  const tickets = list.data?.pages.flatMap((page) => page.items)

  return (
    <div className="mx-auto max-w-5xl space-y-4">
      <PageHeader
        title="Tickets"
        description="Your agency’s requests to the operations team, latest update first."
        actions={<NewTicket />}
      />
      {list.isError && <LoadError error={list.error} retry={() => void list.refetch()} />}
      {list.isPending && <Skeleton className="h-64" />}
      {tickets?.length === 0 && !list.isError && (
        <EmptyState title="You have no tickets yet">
          Choose “New ticket” to ask the operations team, or ask the assistant first.
        </EmptyState>
      )}
      {tickets && tickets.length > 0 && (
        <Card>
          <Table aria-label="Tickets" stack>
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
                  <TableCell lead className="min-w-56">
                    <Link to={`/agency/tickets/${ticket.id}`} className="font-medium hover:text-accent hover:underline">
                      {ticket.title}
                    </Link>
                    <p className="text-xs text-muted tabular-nums">{ticket.ticket_number}</p>
                  </TableCell>
                  <TableCell label="Status">
                    <StatusPill status={ticket.status} />
                  </TableCell>
                  <TableCell label="Type of request">{ticket.intent_code ? label(ticket.intent_code) : 'Not set'}</TableCell>
                  <TableCell label="Booking" className="whitespace-nowrap tabular-nums">
                    {ticket.booking_ref ?? <span className="text-muted">None</span>}
                  </TableCell>
                  <TableCell label="Last update" className="whitespace-nowrap tabular-nums">{formatTime(ticket.updated_at)}</TableCell>
                </TableRow>
              ))}
            </tbody>
          </Table>
        </Card>
      )}
      {list.hasNextPage && (
        <Button variant="secondary" disabled={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()}>
          Show more
        </Button>
      )}
    </div>
  )
}
