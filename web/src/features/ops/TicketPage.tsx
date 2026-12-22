import { Link, useParams } from 'react-router'
import { ApiError } from '@/api/client'
import { Link2 } from 'lucide-react'
import {
  Badge,
  DescriptionList,
  Empty,
  EmptyState,
  EntityRef,
  PageContainer,
  Panel,
  Skeleton,
  SlaChip,
  StatusBadge,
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
import { FreeCancellation, LoadError, PriorityBadge, RaisedVia } from './parts'
import { GivenRating } from './Rating'
import { TicketActions } from './TicketActions'

export function TicketPage() {
  const { ticketId = '' } = useParams()
  const ticket = useTicket(ticketId)
  useLiveTickets()

  if (ticket.error instanceof ApiError && ticket.error.problem.status === 404) {
    return (
      <Panel>
        <EmptyState
          title="Ticket not found"
          action={
            <Link to="/ops/triage" className="text-sm text-accent hover:underline">
              Go to Triage
            </Link>
          }
        >
          It may have been merged into another ticket, or the link is wrong.
        </EmptyState>
      </Panel>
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
    <PageContainer className="space-y-6">
      <Header ticket={ticket} />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        {/* The booking sits under the tabs, not in the side column, so a short conversation leaves no
            empty space beside a long column you have to scroll. */}
        <div className="min-w-0 space-y-6">
        <Tabs defaultValue="conversation" className="min-w-0">
          <TabsList aria-label="Ticket">
            <TabsTrigger value="conversation">Conversation</TabsTrigger>
            <TabsTrigger value="operations">Operations</TabsTrigger>
            <TabsTrigger value="side">Side conversations</TabsTrigger>
            <TabsTrigger value="history">History</TabsTrigger>
            <TabsTrigger value="trace">Agent trace</TabsTrigger>
          </TabsList>
          <TabsContent value="conversation" className="pt-5">
            <Conversation ticket={ticket} requester={names.user(ticket.requester_id)} reply={reply} note={note} />
          </TabsContent>
          <TabsContent value="operations" className="pt-5">
            <OperationsPanel ticketId={ticket.id} bookingRef={ticket.booking_ref ?? undefined} />
          </TabsContent>
          <TabsContent value="side" className="pt-5">
            <SideConversationsPanel ticketId={ticket.id} />
          </TabsContent>
          <TabsContent value="history" className="pt-5">
            <History ticketId={ticket.id} userName={names.user} />
          </TabsContent>
          <TabsContent value="trace" className="pt-5">
            <AgentTracePanel ticketId={ticket.id} />
          </TabsContent>
        </Tabs>
        {ticket.booking_ref && <BookingContextCard bookingRef={ticket.booking_ref} />}
        </div>
        <aside aria-label="About this ticket" className="space-y-4">
          {ticket.status === 'escalated' && ticket.escalation && (
            <EscalationNotice ticket={ticket} escalation={ticket.escalation} />
          )}
          <Details ticket={ticket} names={names} />
          <GivenRating ticketId={ticket.id} />
          <LinkedTickets ticketId={ticket.id} />
          <AgentBriefPanel ticketId={ticket.id} />
          <CopilotActions ticketId={ticket.id} />
          <DocumentList ticketId={ticket.id} />
        </aside>
      </div>
    </PageContainer>
  )
}

function Header({ ticket }: { ticket: Ticket }) {
  const routing = useRoutingReason(ticket.id)
  return (
    <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-4">
      <div className="min-w-0 max-w-3xl space-y-2">
        <EntityRef>{ticket.ticket_number}</EntityRef>
        <h1 className="text-xl font-[650] tracking-tight break-words sm:text-2xl">{ticket.title}</h1>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <SlaChip state={ticket.sla.state} minutesRemaining={ticket.sla.minutes_remaining} />
          <StatusBadge status={ticket.status} />
          <PriorityBadge priority={ticket.priority} />
          {ticket.linked_count > 0 && (
            <Badge>
              <Link2 aria-hidden />
              {ticket.linked_count} linked {ticket.linked_count === 1 ? 'ticket' : 'tickets'}
            </Badge>
          )}
        </div>
        {routing.data && (
          <p className="text-meta text-muted">
            Routed to <span className="text-ink">{routing.data}</span>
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
  const items = [
    {
      label: 'Assigned to',
      value: ticket.assignee_id ? names.user(ticket.assignee_id) : <span className="text-muted">Nobody yet</span>,
    },
    { label: 'Agency', value: names.agency(ticket.agency_id) },
    { label: 'Requester', value: names.user(ticket.requester_id) },
    {
      label: 'Request',
      value: (
        <>
          {ticket.intent_code ? names.intent(ticket.intent_code) : <Empty label="Request type not set" />}
          {ticket.intent_source === 'suggested' && (
            <span className="block text-xs text-muted">
              Suggested{ticket.intent_confidence != null && `, ${formatMatch(ticket.intent_confidence)}`}
            </span>
          )}
          {ticket.intent_source === 'agent' && <span className="block text-xs text-muted">Set by the assistant</span>}
          <span className="block">
            <ChangeIntent ticket={ticket} />
          </span>
        </>
      ),
    },
    ...(ticket.region ? [{ label: 'Region', value: REGION[ticket.region] }] : []),
    ...(ticket.booking_ref ? [{ label: 'Booking', value: <EntityRef>{ticket.booking_ref}</EntityRef> }] : []),
    ...(ticket.check_in_at
      ? [{ label: 'Check-in', value: formatHotelTime(ticket.check_in_at, ticket.hotel_timezone) }]
      : []),
    { label: 'Free cancellation', value: <FreeCancellation ticket={ticket} /> },
    ...(sla.first_response_due_at ? [{ label: 'First reply due', value: formatTime(sla.first_response_due_at) }] : []),
    ...(sla.resolution_due_at
      ? [{ label: 'Resolution due', value: formatTime(sla.resolution_due_at), hint: DUE_REASON[sla.due_reason] }]
      : []),
    {
      label: 'Raised',
      value: (
        <span className="inline-flex flex-wrap items-center gap-x-1.5">
          <span className="tabular-nums">{formatTime(ticket.created_at)}</span>
          <span className="text-muted">via</span> <RaisedVia via={ticket.created_via} />
        </span>
      ),
    },
  ]
  return (
    <section aria-labelledby="ticket-details">
      <Panel className="px-4 py-4">
        <h2 id="ticket-details" className="mb-3 text-sm font-semibold">
          Details
        </h2>
        <DescriptionList items={items} />
      </Panel>
    </section>
  )
}
