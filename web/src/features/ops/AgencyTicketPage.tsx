import { Link, useParams } from 'react-router'
import { ApiError } from '@/api/client'
import { Card, CardContent, CardHeader, CardTitle, EmptyState, Skeleton, StatusPill } from '@/design'
import { type Ticket, useIntents, useLiveTickets, useTicket } from './api'
import { Composer, Thread } from './Conversation'
import { useDraft } from './drafts'
import { formatHotelTime, formatTime } from './format'
import { RateTicket } from './Rating'
import { Fact, FreeCancellation, LoadError } from './parts'

export function AgencyTicketPage() {
  const { ticketId = '' } = useParams()
  const ticket = useTicket(ticketId)
  useLiveTickets()

  if (ticket.error instanceof ApiError && ticket.error.problem.status === 404) {
    return (
      <EmptyState title="Ticket not found">
        <Link to="/agency/tickets" className="text-accent underline">
          Go to your tickets
        </Link>
      </EmptyState>
    )
  }
  if (ticket.data) return <AgencyTicket key={ticketId} ticket={ticket.data} />
  if (ticket.isError) return <LoadError error={ticket.error} retry={() => void ticket.refetch()} />
  return <Skeleton className="h-96" />
}

function AgencyTicket({ ticket }: { ticket: Ticket }) {
  const message = useDraft(ticket.id, 'public')
  return (
    <div className="max-w-[75rem] space-y-5">
      <header className="space-y-2">
        <h1 className="text-xl font-[650] tracking-tight break-words sm:text-2xl">{ticket.title}</h1>
        <div className="flex items-center gap-2 text-sm">
          <span className="text-muted tabular-nums">{ticket.ticket_number}</span>
          <StatusPill status={ticket.status} />
        </div>
      </header>
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-4">
          <Thread ticket={ticket} requester={ticket.created_by.display_name} />
          {(ticket.status === 'resolved' || ticket.status === 'closed') && <RateTicket ticketId={ticket.id} />}
          {ticket.status === 'closed' ? (
            <p className="text-sm text-muted">
              This ticket is closed.{' '}
              <Link to="/agency/tickets" className="text-accent underline">
                Raise a new ticket
              </Link>{' '}
              if you still need help.
            </p>
          ) : (
            <div className="rounded-lg border border-line bg-surface p-4">
              <Composer draft={message} label="Message to the operations team" action="Send">
                {ticket.status === 'resolved'
                  ? 'Not solved? A message within 7 days of resolving opens the ticket again.'
                  : 'The operations team sees this.'}
              </Composer>
            </div>
          )}
        </div>
        <Details ticket={ticket} />
      </div>
    </div>
  )
}

function Details({ ticket }: { ticket: Ticket }) {
  const { label } = useIntents()
  return (
    <Card aria-labelledby="ticket-details">
      <CardHeader>
        <CardTitle id="ticket-details">Details</CardTitle>
      </CardHeader>
      <CardContent>
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2">
          <Fact label="Type of request">{ticket.intent_code ? label(ticket.intent_code) : 'Not set'}</Fact>
          {ticket.booking_ref && (
            <>
              <Fact label="Booking">{ticket.booking_ref}</Fact>
              {ticket.check_in_at && (
                <Fact label="Check-in">{formatHotelTime(ticket.check_in_at, ticket.hotel_timezone)}</Fact>
              )}
              <Fact label="Free cancellation">
                <FreeCancellation ticket={ticket} />
              </Fact>
            </>
          )}
          <Fact label="Raised">{formatTime(ticket.created_at)}</Fact>
          <Fact label="Last update">{formatTime(ticket.updated_at)}</Fact>
        </dl>
      </CardContent>
    </Card>
  )
}
