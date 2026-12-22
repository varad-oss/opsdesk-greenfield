import { useId, useState } from 'react'
import { Button, Dialog, DialogClose, DialogContent, DialogTrigger, Textarea } from '@/design'

type Props = {
  /** The button that opens the dialog and the one that confirms it. */
  label: string
  title: string
  description?: string
  noteLabel: string
  /** The opening button's look: primary when this is the screen's main action. */
  variant?: 'primary' | 'secondary'
  save: {
    mutate: (note: string | undefined, options: { onSuccess: () => void }) => void
    isPending: boolean
    error: Error | null
  }
}

/** Asks for confirmation, and for an optional note that is kept in the history. */
export function NoteDialog({ label, title, description, noteLabel, variant = 'secondary', save }: Props) {
  const [open, setOpen] = useState(false)
  const [note, setNote] = useState('')
  const id = useId()

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant={variant} size="sm">
          {label}
        </Button>
      </DialogTrigger>
      <DialogContent title={title} description={description}>
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault()
            save.mutate(note.trim() || undefined, { onSuccess: () => setOpen(false) })
          }}
        >
          <label htmlFor={id} className="text-sm font-medium">
            {noteLabel}
          </label>
          <Textarea id={id} className="mt-1" maxLength={1_000} value={note} onChange={(e) => setNote(e.target.value)} />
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
            <Button type="submit" size="sm" disabled={save.isPending}>
              {label}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}
