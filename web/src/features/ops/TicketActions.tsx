import { useId, useState } from 'react'
import type { TicketStatus } from '@/api/common'
import { useAuth } from '@/app/auth'
import { Button, Dialog, DialogClose, DialogContent, DialogTrigger, Textarea } from '@/design'
import { AssignTicket } from './AssignTicket'
import { type Ticket, useAssign, useSetStatus } from './api'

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
  const busy = assign.isPending || status.isPending
  const error = status.error ?? assign.error

  return (
    <div className="space-y-2">
      <div role="group" aria-label="Ticket actions" className="flex flex-wrap gap-2">
        {me && !ticket.assignee_id && !finished && (
          <Button size="sm" disabled={busy} onClick={() => assign.mutate(me)}>
            Assign to me
          </Button>
        )}
        {!finished && ticket.status !== 'escalated' && <AssignTicket ticket={ticket} />}
        {ACTIONS[ticket.status].map((action) =>
          action.confirm ? (
            <ConfirmStatus key={action.to} ticket={ticket} action={action} />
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

function ConfirmStatus({ ticket, action }: { ticket: Ticket; action: Action }) {
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState('')
  const status = useSetStatus(ticket.id)
  const id = useId()
  const verb = action.label.split(' ')[0]

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="secondary" size="sm">
          {action.label}
        </Button>
      </DialogTrigger>
      <DialogContent title={`${verb} ${ticket.ticket_number}`} description={action.confirm}>
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault()
            status.mutate({ to: action.to, reason: reason.trim() || undefined }, { onSuccess: () => setOpen(false) })
          }}
        >
          <label htmlFor={id} className="text-sm font-medium">
            Reason (optional)
          </label>
          <Textarea id={id} className="mt-1" maxLength={1_000} value={reason} onChange={(e) => setReason(e.target.value)} />
          {status.error && (
            <p role="alert" className="text-sm text-danger">
              {status.error.message}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <DialogClose asChild>
              <Button variant="ghost" size="sm">
                Cancel
              </Button>
            </DialogClose>
            <Button type="submit" size="sm" disabled={status.isPending}>
              {action.label}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}
