import { useAuth } from '@/app/auth'
import { Button, Card, CardContent, CardHeader, CardTitle } from '@/design'
import { ESCALATION_DESK, type Ticket, useMoveEscalation, useNames, useTimeline } from './api'
import { formatTime } from './format'
import { NoteDialog } from './NoteDialog'

type Summary = NonNullable<Ticket['escalation']>

export function escalationState({ state, to_user_id }: Pick<Summary, 'state' | 'to_user_id'>, name: (id: string) => string) {
  if (state === 'accepted' && to_user_id) return `Accepted by ${name(to_user_id)}`
  return `Waiting for ${to_user_id ? name(to_user_id) : 'the escalation desk'}`
}

export function AcceptEscalation({ ticketId, escalationId }: { ticketId: string; escalationId: string }) {
  const accept = useMoveEscalation(ticketId, escalationId, 'accept')
  return (
    <span>
      <Button size="sm" disabled={accept.isPending} onClick={() => accept.mutate(undefined)}>
        Accept
      </Button>
      {accept.error && (
        <span role="alert" className="block text-sm text-danger">
          {accept.error.message}
        </span>
      )}
    </span>
  )
}

/** What the escalation desk can do with an escalated ticket. Others see no buttons, and the server refuses them. */
export function EscalationActions({ ticket, escalation }: { ticket: Ticket; escalation: Summary }) {
  const { principal } = useAuth()
  const resolve = useMoveEscalation(ticket.id, escalation.escalation_id, 'resolve')
  const back = useMoveEscalation(ticket.id, escalation.escalation_id, 'return')
  if (!principal || !ESCALATION_DESK.includes(principal.role)) return null
  return (
    <>
      {escalation.state === 'open' && <AcceptEscalation ticketId={ticket.id} escalationId={escalation.escalation_id} />}
      <NoteDialog
        label="Return to desk"
        title={`Return ${ticket.ticket_number}`}
        description="The ticket goes back to its desk, open and without an owner."
        noteLabel="Note (optional)"
        save={back}
      />
      {escalation.state === 'accepted' && (
        <NoteDialog
          label="Resolve"
          title={`Resolve ${ticket.ticket_number}`}
          description="This resolves the escalation and the ticket. The agency sees that the ticket is resolved."
          noteLabel="Note (optional)"
          save={resolve}
        />
      )}
    </>
  )
}

/** Why the ticket was escalated, by whom, and who has it now. */
export function EscalationNotice({ ticket, escalation }: { ticket: Ticket; escalation: Summary }) {
  const names = useNames()
  const timeline = useTimeline(ticket.id)
  const entry = timeline.data?.findLast(({ type }) => type === 'ticket.escalated')
  return (
    <Card aria-labelledby="ticket-escalation">
      <CardHeader>
        <CardTitle id="ticket-escalation">Escalation</CardTitle>
      </CardHeader>
      <CardContent className="space-y-1 text-sm">
        {typeof entry?.data.reason === 'string' && <p className="break-words">{entry.data.reason}</p>}
        <p className="text-muted">
          {escalationState(escalation, names.user)}. Escalated{entry && ` by ${entry.actor.display_name}`}{' '}
          {formatTime(escalation.escalated_at)}.
        </p>
      </CardContent>
    </Card>
  )
}
