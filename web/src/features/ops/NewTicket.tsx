import { Plus } from 'lucide-react'
import { type ComponentProps, type ReactElement, useEffect, useId, useState } from 'react'
import { useNavigate } from 'react-router'
import { ApiError } from '@/api/client'
import { useAuth } from '@/app/auth'
import { Button, Dialog, DialogClose, DialogContent, DialogTrigger, Input, Select, Textarea } from '@/design'
import { type IntentCode, useCreateTicket, useIntents, useSuggestedIntent } from './api'

export function NewTicket() {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button>
          <Plus aria-hidden /> New ticket
        </Button>
      </DialogTrigger>
      <DialogContent title="New ticket" description="The operations team answers here, on the ticket.">
        <NewTicketForm />
      </DialogContent>
    </Dialog>
  )
}

const EMPTY = { title: '', description: '', booking: '', intent: '' as IntentCode | '', suggested: false }

function NewTicketForm() {
  const { principal } = useAuth()
  const navigate = useNavigate()
  const create = useCreateTicket()
  const { intents, label } = useIntents()
  // The key belongs to these exact fields: sending them again is a retry, changing one makes a new request.
  const [form, setForm] = useState({ ...EMPTY, key: '' })
  const edit = (fields: Partial<typeof EMPTY>) => setForm({ ...form, ...fields, key: crypto.randomUUID() })

  const guess = useSuggestedIntent(useDebounced(`${form.title}\n${form.description}`.trim())).data
  const suggestion = guess && guess !== form.intent ? guess : null

  const problem = create.error instanceof ApiError ? create.error.problem : null
  const bookingError = problem?.errors?.find((error) => error.field === 'body.booking_ref')?.message

  function submit() {
    if (!principal?.agency_id || !principal.user_id) return
    create.mutate(
      {
        key: form.key,
        agency_id: principal.agency_id,
        requester_id: principal.user_id,
        title: form.title,
        description: form.description,
        booking_ref: form.booking.trim().toUpperCase() || undefined,
        intent_code: form.intent || undefined,
        intent_source: form.intent ? (form.suggested ? 'suggested' : 'manual') : undefined,
      },
      { onSuccess: (ticket) => navigate(`/agency/tickets/${ticket.id}`) },
    )
  }

  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault()
        submit()
      }}
    >
      <Field label="Subject">
        {(props) => (
          <Input {...props} required maxLength={200} value={form.title} onChange={(e) => edit({ title: e.target.value })} />
        )}
      </Field>
      <Field label="Details">
        {(props) => (
          <Textarea
            {...props}
            required
            maxLength={10_000}
            value={form.description}
            onChange={(e) => edit({ description: e.target.value })}
          />
        )}
      </Field>
      <Field label="Booking reference (optional)" error={bookingError}>
        {(props) => (
          <Input
            {...props}
            placeholder="TBOH-123456"
            pattern="\s*[Tt][Bb][Oo][Hh]-\d{6}\s*"
            title="TBOH- and six digits, for example TBOH-123456"
            value={form.booking}
            onChange={(e) => edit({ booking: e.target.value })}
          />
        )}
      </Field>
      <div className="space-y-2">
        <Field label="Type of request">
          {(props) => (
            <Select
              {...props}
              value={form.intent}
              onChange={(e) => edit({ intent: e.target.value as IntentCode | '', suggested: false })}
            >
              <option value="">Not sure</option>
              {intents.map((intent) => (
                <option key={intent.code} value={intent.code}>
                  {intent.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {suggestion && (
          <button
            type="button"
            className="rounded-full bg-accent-soft px-3 py-1 text-sm font-medium text-accent-strong hover:brightness-95"
            onClick={() => edit({ intent: suggestion, suggested: true })}
          >
            Use “{label(suggestion)}”
          </button>
        )}
      </div>
      {create.error && !bookingError && (
        <p role="alert" className="text-sm text-danger">
          {create.error.message}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <DialogClose asChild>
          <Button variant="ghost">Cancel</Button>
        </DialogClose>
        <Button type="submit" disabled={create.isPending}>
          Raise ticket
        </Button>
      </div>
    </form>
  )
}

type FieldProps = Pick<ComponentProps<'input'>, 'id' | 'aria-invalid' | 'aria-describedby'>

function Field({ label, error, children }: { label: string; error?: string; children: (props: FieldProps) => ReactElement }) {
  const id = useId()
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      {children({ id, 'aria-invalid': error ? true : undefined, 'aria-describedby': error ? `${id}-error` : undefined })}
      {error && (
        <p id={`${id}-error`} role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}
    </div>
  )
}

/** The text once typing has paused, so that each letter does not ask the server. */
function useDebounced(text: string) {
  const [settled, setSettled] = useState(text)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(text), 400)
    return () => clearTimeout(timer)
  }, [text])
  return settled
}
