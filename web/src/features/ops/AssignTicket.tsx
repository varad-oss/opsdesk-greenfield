import { useId, useState } from 'react'
import { Button, Dialog, DialogClose, DialogContent, DialogTrigger, Select } from '@/design'
import { type Ticket, useReassign, useStaff } from './api'

/** Gives a ticket to a person, to whoever the routing rules choose, or back to triage. */
export function AssignTicket({ ticket }: { ticket: Ticket }) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="secondary" size="sm">
          {ticket.assignee_id ? 'Reassign' : 'Assign'}
        </Button>
      </DialogTrigger>
      <DialogContent
        title="Assign ticket"
        description="The rules look at region, who is online, skills, priority and open tickets."
      >
        <AssignForm ticket={ticket} onDone={() => setOpen(false)} />
      </DialogContent>
    </Dialog>
  )
}

function AssignForm({ ticket, onDone }: { ticket: Ticket; onDone: () => void }) {
  const id = useId()
  const [person, setPerson] = useState('')
  const staff = useStaff()
  const reassign = useReassign(ticket.id)
  const send = (to: Parameters<typeof reassign.mutate>[0]) => reassign.mutate(to, { onSuccess: onDone })

  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault()
        send({ person })
      }}
    >
      <div className="space-y-1">
        <label htmlFor={id} className="text-sm font-medium">
          Person
        </label>
        <Select id={id} required value={person} onChange={(event) => setPerson(event.target.value)}>
          <option value="">Choose a person</option>
          {staff
            .filter((user) => user.id !== ticket.assignee_id)
            .map((user) => (
              <option key={user.id} value={user.id}>
                {user.name} ({user.status})
              </option>
            ))}
        </Select>
      </div>
      {reassign.error && (
        <p role="alert" className="text-sm text-danger">
          {reassign.error.message}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="secondary" size="sm" disabled={reassign.isPending} onClick={() => send('rules')}>
          Route by the rules
        </Button>
        {ticket.assignee_id && (
          <Button variant="secondary" size="sm" disabled={reassign.isPending} onClick={() => send('triage')}>
            Put back in triage
          </Button>
        )}
        <span className="ml-auto flex gap-2">
          <DialogClose asChild>
            <Button variant="ghost" size="sm">
              Cancel
            </Button>
          </DialogClose>
          <Button type="submit" size="sm" disabled={reassign.isPending || !person}>
            Assign
          </Button>
        </span>
      </div>
    </form>
  )
}
