import type { TicketStatus } from '@/api/common'
import { useAuth } from '@/app/auth'
import { Button } from '@/design'
import { AssignTicket } from './AssignTicket'
import { type Ticket, useAssign, useSetStatus } from './api'
import { EscalateTicket } from './EscalateTicket'
import { EscalationActions } from './Escalation'
import { NoteDialog } from './NoteDialog'

type Action = { to: TicketStatus; label: string; confirm?: string }

const OPEN: Action = { to: 'open', label: 'Mark as open' }
const PENDING: Action = { to: 'pending', label: 'Mark as pending' }
const RESOLVE: Action = {
  to: 'resolved',
  label: 'Resolve',
  confirm: 'The agency sees that the ticket is resolved. A reply from them within 7 days opens it again.',
}
const CLOSE: Action = { to: 'closed', label: 'Close ticket', confirm: 'A closed ticket cannot be opened again.' }

// The changes people may make by hand (backend `cases/transitions.py`); the server refuses any other.
const ACTIONS: Record<TicketStatus, Action[]> = {
  new: [OPEN, RESOLVE],
  open: [PENDING, RESOLVE],
  pending: [OPEN, RESOLVE],
  escalated: [],
  resolved: [CLOSE],
  closed: [],
}

export function TicketActions({ ticket }: { ticket: Ticket }) {
  const { principal } = useAuth()
  const assign = useAssign(ticket.id)
  const status = useSetStatus(ticket.id)
  const me = principal?.user_id
  const finished = ticket.status === 'resolved' || ticket.status === 'closed'
  const escalated = ticket.status === 'escalated'
  const busy = assign.isPending || status.isPending
  const error = status.error ?? assign.error
  const takeIt = Boolean(me && !ticket.assignee_id && !finished && !escalated)

  return (
    <div className="space-y-2">
      <div role="group" aria-label="Ticket actions" className="flex flex-wrap gap-2">
        {takeIt && me && (
          <Button size="sm" disabled={busy} onClick={() => assign.mutate(me)}>
            Assign to me
          </Button>
        )}
        {!finished && !escalated && <AssignTicket ticket={ticket} />}
        {!finished && !escalated && <EscalateTicket ticket={ticket} />}
        {escalated && ticket.escalation && <EscalationActions ticket={ticket} escalation={ticket.escalation} />}
        {ACTIONS[ticket.status].map((action) =>
          action.confirm ? (
            <ConfirmStatus key={action.to} ticket={ticket} action={action} primary={!takeIt && action.to !== 'closed'} />
          ) : (
            <Button
              key={action.to}
              variant="secondary"
              size="sm"
              disabled={busy}
              onClick={() => status.mutate({ to: action.to })}
            >
              {action.label}
            </Button>
          ),
        )}
      </div>
      {error && (
        <p role="alert" className="text-sm text-danger">
          {error.message}
        </p>
      )}
    </div>
  )
}

/** One button per screen is primary: "Assign to me" while nobody has the ticket, then "Resolve". */
function ConfirmStatus({ ticket, action, primary }: { ticket: Ticket; action: Action; primary: boolean }) {
  const { mutate, isPending, error } = useSetStatus(ticket.id)
  return (
    <NoteDialog
      label={action.label}
      title={`${action.label.split(' ')[0]} ${ticket.ticket_number}`}
      description={action.confirm}
      noteLabel="Reason (optional)"
      variant={primary ? 'primary' : 'secondary'}
      save={{ mutate: (reason, options) => mutate({ to: action.to, reason }, options), isPending, error }}
    />
  )
}
