import { useState } from 'react'
import { Button, Dialog, DialogClose, DialogContent, DialogTrigger } from '@/design'
import { type IntentCode, type Ticket, useSetIntent } from './api'
import { IntentPicker } from './IntentPicker'

/** Lets staff correct the type of a request. */
export function ChangeIntent({ ticket }: { ticket: Ticket }) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <button type="button" className="text-xs text-accent underline">
          Change type
        </button>
      </DialogTrigger>
      <DialogContent title="Change type of request" description="The change is recorded in the history and the audit log.">
        <ChangeForm ticket={ticket} onSaved={() => setOpen(false)} />
      </DialogContent>
    </Dialog>
  )
}

function ChangeForm({ ticket, onSaved }: { ticket: Ticket; onSaved: () => void }) {
  const [intent, setIntent] = useState<IntentCode | ''>(ticket.intent_code ?? '')
  const save = useSetIntent(ticket.id)
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault()
        if (intent) save.mutate(intent, { onSuccess: onSaved })
      }}
    >
      <IntentPicker value={intent} onChange={setIntent} text={`${ticket.title}\n${ticket.description}`} />
      {save.error && (
        <p role="alert" className="text-sm text-danger">
          {save.error.message}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <DialogClose asChild>
          <Button variant="ghost" size="sm">
            Cancel
          </Button>
        </DialogClose>
        <Button type="submit" size="sm" disabled={save.isPending || !intent || intent === ticket.intent_code}>
          Save type
        </Button>
      </div>
    </form>
  )
}
