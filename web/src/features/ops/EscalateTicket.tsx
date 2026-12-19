import { useId, useState } from 'react'
import { Button, Dialog, DialogClose, DialogContent, DialogTrigger, Select, Textarea } from '@/design'
import { ESCALATION_DESK, type Ticket, useEscalate, useStaff } from './api'

/** Hands a ticket to the escalation manager, with the reason they will read first. */
export function EscalateTicket({ ticket }: { ticket: Ticket }) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="secondary" size="sm">
          Escalate
        </Button>
      </DialogTrigger>
      <DialogContent
        title={`Escalate ${ticket.ticket_number}`}
        description="The ticket leaves your queue. The agency sees that it is escalated, but not your reason."
      >
        <EscalateForm ticket={ticket} onDone={() => setOpen(false)} />
      </DialogContent>
    </Dialog>
  )
}

function EscalateForm({ ticket, onDone }: { ticket: Ticket; onDone: () => void }) {
  const id = useId()
  const [reason, setReason] = useState('')
  const [to, setTo] = useState('')
  const [key] = useState(() => crypto.randomUUID()) // a second click is the same escalation
  const managers = useStaff().filter((user) => ESCALATION_DESK.includes(user.role))
  const escalate = useEscalate(ticket.id)

  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault()
        escalate.mutate({ key, reason: reason.trim(), to: to || undefined }, { onSuccess: onDone })
      }}
    >
      <div className="space-y-1">
        <label htmlFor={`${id}-reason`} className="text-sm font-medium">
          Reason
        </label>
        <Textarea
          id={`${id}-reason`}
          required
          maxLength={1_000}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
      </div>
      <div className="space-y-1">
        <label htmlFor={`${id}-to`} className="text-sm font-medium">
          Send to
        </label>
        <Select id={`${id}-to`} value={to} onChange={(event) => setTo(event.target.value)}>
          <option value="">Anyone on the escalation desk</option>
          {managers.map((user) => (
            <option key={user.id} value={user.id}>
              {user.name}
            </option>
          ))}
        </Select>
      </div>
      {escalate.error && (
        <p role="alert" className="text-sm text-danger">
          {escalate.error.message}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <DialogClose asChild>
          <Button variant="ghost" size="sm">
            Cancel
          </Button>
        </DialogClose>
        <Button type="submit" size="sm" disabled={escalate.isPending || !reason.trim()}>
          Escalate
        </Button>
      </div>
    </form>
  )
}
