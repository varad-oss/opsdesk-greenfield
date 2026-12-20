import { Link, useParams } from 'react-router'
import { ApiError } from '@/api/client'
import {
  Badge,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  EmptyState,
  Skeleton,
  SlaChip,
  StatusPill,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from '@/design'
import { AgentBriefPanel, AgentTracePanel, CopilotActions } from '@/features/assist'
import { BookingContextCard, DocumentList, OperationsPanel, SideConversationsPanel } from '@/features/travel'
import { type Ticket, useLiveTickets, useNames, useRoutingReason, useTicket } from './api'
import { ChangeIntent } from './ChangeIntent'
import { Conversation } from './Conversation'
import { useDraft } from './drafts'
import { EscalationNotice } from './Escalation'
import { formatHotelTime, formatTime, REGION } from './format'
import { History } from './History'
import { formatMatch } from './IntentPicker'
import { LinkedTickets } from './LinkedTickets'
import { Fact, FreeCancellation, LoadError, PriorityBadge, RaisedVia } from './parts'
import { GivenRating } from './Rating'
import { TicketActions } from './TicketActions'

export function TicketPage() {
  const { ticketId = '' } = useParams()
  const ticket = useTicket(ticketId)
  useLiveTickets()

  if (ticket.error instanceof ApiError && ticket.error.problem.status === 404) {
    return (
      <EmptyState title="Ticket not found">
        <Link to="/ops/triage" className="text-accent underline">
          Go to Triage
        </Link>
      </EmptyState>
    )
  }
  if (ticket.data) return <Workspace key={ticketId} ticket={ticket.data} />
  if (ticket.isError) return <LoadError error={ticket.error} retry={() => void ticket.refetch()} />
  return <Skeleton className="h-96" />
}

function Workspace({ ticket }: { ticket: Ticket }) {
  const names = useNames()
  // Kept here so that a draft survives a look at another tab.
  const reply = useDraft(ticket.id, 'public')
  const note = useDraft(ticket.id, 'internal')

  return (
    <div className="space-y-5">
      <Header ticket={ticket} />
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="space-y-5">
          <Tabs defaultValue="conversation">
            <TabsList aria-label="Ticket">
              <TabsTrigger value="conversation">Conversation</TabsTrigger>
              <TabsTrigger value="history">History</TabsTrigger>
              <TabsTrigger value="trace">Agent trace</TabsTrigger>
            </TabsList>
            <TabsContent value="conversation" className="pt-4">
              <Conversation ticket={ticket} requester={names.user(ticket.requester_id)} reply={reply} note={note} />
            </TabsContent>
            <TabsContent value="history" className="pt-4">
              <History ticketId={ticket.id} userName={names.user} />
            </TabsContent>
            <TabsContent value="trace" className="pt-4">
              <AgentTracePanel ticketId={ticket.id} />
            </TabsContent>
          </Tabs>
          <OperationsPanel ticketId={ticket.id} bookingRef={ticket.booking_ref ?? undefined} />
          <SideConversationsPanel ticketId={ticket.id} />
        </div>
        <div className="space-y-4">
          {ticket.status === 'escalated' && ticket.escalation && (
            <EscalationNotice ticket={ticket} escalation={ticket.escalation} />
          )}
          <Details ticket={ticket} names={names} />
          <GivenRating ticketId={ticket.id} />
          <LinkedTickets ticketId={ticket.id} />
          {ticket.booking_ref && <BookingContextCard bookingRef={ticket.booking_ref} />}
          <AgentBriefPanel ticketId={ticket.id} />
          <CopilotActions ticketId={ticket.id} />
          <DocumentList ticketId={ticket.id} />
        </div>
      </div>
    </div>
  )
}

function Header({ ticket }: { ticket: Ticket }) {
  const routing = useRoutingReason(ticket.id)
  return (
    <header className="flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0 space-y-2">
        <h1 className="text-xl font-semibold break-words">{ticket.title}</h1>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted tabular-nums">{ticket.ticket_number}</span>
          <StatusPill status={ticket.status} />
          <PriorityBadge priority={ticket.priority} />
          <SlaChip state={ticket.sla.state} minutesRemaining={ticket.sla.minutes_remaining} />
          {ticket.linked_count > 0 && (
            <Badge>
              {ticket.linked_count} linked {ticket.linked_count === 1 ? 'ticket' : 'tickets'}
            </Badge>
          )}
        </div>
        {routing.data && (
          <p className="text-sm text-muted">
            Routed to: <span className="text-ink">{routing.data}</span>
          </p>
        )}
      </div>
      <TicketActions ticket={ticket} />
    </header>
  )
}

const DUE_REASON: Record<Ticket['sla']['due_reason'], string> = {
  priority: 'set by priority',
  lcd: 'set by the free cancellation deadline',
  check_in: 'set by check-in',
}

function Details({ ticket, names }: { ticket: Ticket; names: ReturnType<typeof useNames> }) {
  const { sla } = ticket
  return (
    <Card aria-labelledby="ticket-details">
      <CardHeader>
        <CardTitle id="ticket-details">Details</CardTitle>
      </CardHeader>
      <CardContent>
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2">
          <Fact label="Assigned to">
            {ticket.assignee_id ? names.user(ticket.assignee_id) : <span className="text-muted">Nobody yet</span>}
          </Fact>
          <Fact label="Agency">{names.agency(ticket.agency_id)}</Fact>
          <Fact label="Requester">{names.user(ticket.requester_id)}</Fact>
          <Fact label="Request">
            {ticket.intent_code ? names.intent(ticket.intent_code) : 'Not set'}
            {ticket.intent_source === 'suggested' && (
              <span className="block text-xs text-muted">
                Suggested{ticket.intent_confidence != null && `, ${formatMatch(ticket.intent_confidence)}`}
              </span>
            )}
            {ticket.intent_source === 'agent' && <span className="block text-xs text-muted">Set by the assistant</span>}
            <span className="block">
              <ChangeIntent ticket={ticket} />
            </span>
          </Fact>
          {ticket.region && <Fact label="Region">{REGION[ticket.region]}</Fact>}
          {ticket.booking_ref && <Fact label="Booking">{ticket.booking_ref}</Fact>}
          {ticket.check_in_at && (
            <Fact label="Check-in">{formatHotelTime(ticket.check_in_at, ticket.hotel_timezone)}</Fact>
          )}
          <Fact label="Free cancellation">
            <FreeCancellation ticket={ticket} />
          </Fact>
          {sla.first_response_due_at && <Fact label="First reply due">{formatTime(sla.first_response_due_at)}</Fact>}
          {sla.resolution_due_at && (
            <Fact label="Resolution due">
              {formatTime(sla.resolution_due_at)}
              <span className="block text-xs text-muted">{DUE_REASON[sla.due_reason]}</span>
            </Fact>
          )}
          <Fact label="Raised">
            <RaisedVia via={ticket.created_via} /> {formatTime(ticket.created_at)}
          </Fact>
        </dl>
      </CardContent>
    </Card>
  )
}
