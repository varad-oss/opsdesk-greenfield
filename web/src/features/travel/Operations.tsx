import { useMutation } from '@tanstack/react-query'
import { Plus, RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { Button, Card, CardContent, CardHeader, CardTitle, Input, Select, Skeleton } from '@/design'
import { getQuote, openQuote, updateOperation, useClock, useLedgerAction, useOperations, useOperator,
  type Action, type Decision, type Operation, type Quote } from './ledger'
import { OperationDetails, QuoteDetails } from './QuoteDetails'

type Ticket = { ticketId: string; bookingRef?: string }

function NewOperation({ ticketId, bookingRef, now }: Required<Ticket> & { now: number }) {
  const [editing, setEditing] = useState(false)
  const [dates, setDates] = useState(false)
  const [checkIn, setCheckIn] = useState('')
  const [waiver, setWaiver] = useState('')
  const preview = useMutation({ mutationFn: getQuote, retry: false, networkMode: 'always' })
  const open = useLedgerAction((quote: Quote) => openQuote(ticketId, quote))
  const quote = preview.data
  const expired = !!quote && Date.parse(quote.valid_until) <= now
  function reset() {
    open.reset()
    preview.reset()
  }
  if (!editing) return <Button size="sm" onClick={() => setEditing(true)}><Plus aria-hidden />New operation</Button>
  return <fieldset className="space-y-3 rounded-md border border-line p-3 text-sm"
    disabled={preview.isPending || open.isPending}>
    {quote ? <QuoteDetails quote={quote} expired={expired} /> : <>
      <label className="block">Operation for {bookingRef}
        <Select value={dates ? 'change_dates' : 'cancel_booking'} onChange={e => {
          setDates(e.target.value === 'change_dates')
          reset()
        }}>
          <option value="cancel_booking">Cancel booking</option>
          <option value="change_dates">Move check-in one day later</option>
        </Select>
      </label>
      {dates ? <label className="block">New check-in (next day, same rate)
        <Input type="date" value={checkIn} onChange={e => setCheckIn(e.target.value)} />
      </label> : <label className="block">Approved waiver ID (optional)
        <Input value={waiver} onChange={e => setWaiver(e.target.value)} placeholder="From the supplier conversation" />
      </label>}
    </>}
    <div className="flex flex-wrap gap-2">
      {quote ? <>
        <Button size="sm" disabled={expired} onClick={() => open.mutate(quote, {
          onSuccess: () => { reset(); setEditing(false); setWaiver(''); setCheckIn('') },
        })}>Open for consent</Button>
        <Button size="sm" variant="secondary" onClick={reset}>Edit request</Button>
      </> : <Button size="sm" disabled={dates && !checkIn} onClick={() => preview.mutate({
        booking_ref: bookingRef, item_ids: [], operation_type: dates ? 'change_dates' : 'cancel_booking',
        params: dates ? { check_in: checkIn } : waiver.trim() ? { waiver_id: waiver.trim() } : {},
      })}>Preview quote</Button>}
      <Button size="sm" variant="ghost" onClick={() => { reset(); setEditing(false) }}>Discard</Button>
    </div>
    <p className="text-muted">The booking stays unchanged until submission.</p>
    {(preview.error || open.error) && <p role="alert">{(preview.error ?? open.error)?.message}</p>}
  </fieldset>
}

function ConsentForm({ record }: { record: (action: Action) => void }) {
  const [decision, setDecision] = useState<Decision | ''>('')
  const [evidence, setEvidence] = useState('')
  const [checked, setChecked] = useState(false)
  return <div className="space-y-3 rounded-md bg-sunken p-3">
    <label className="block">Agency decision
      <Select value={decision} onChange={e => { setDecision(e.target.value as Decision); setChecked(false) }}>
        <option value="">Select a decision</option>
        <option value="approved">Approved</option>
        <option value="declined">Declined</option>
      </Select>
    </label>
    <label className="block">Evidence message ID (optional)
      <Input value={evidence} onChange={e => setEvidence(e.target.value)} />
    </label>
    <label className="flex items-center gap-2">
      <input type="checkbox" checked={checked} disabled={!decision} onChange={e => setChecked(e.target.checked)} />
      I received this agency decision for the exact quote and terms above.
    </label>
    <Button size="sm" disabled={!decision || !checked} onClick={() => decision && record({ decision, evidence })}>
      {decision === 'declined' ? 'Record decline and withdraw' : 'Record consent'}
    </Button>
  </div>
}

const confirmations = {
  execute: 'Submit to supplier',
  requote: 'Replace quote and reset consent',
  withdraw: 'Confirm withdrawal',
}

function Controls({ op, expired }: { op: Operation; expired: boolean }) {
  const { canApprove } = useOperator()
  const save = useLedgerAction((action: Action) => updateOperation(op, action))
  const [pending, setPending] = useState<keyof typeof confirmations>()
  const failure = op.state === 'failed' && !op.external_ref &&
    !op.history?.some(entry => entry.state === 'submitted')
  const retry = failure && op.last_error?.code === 'upstream_unavailable'
  const changeable = ['awaiting_consent', 'consented', 'awaiting_approval', 'approved', 'expired'].includes(op.state)
    || retry || (failure && op.last_error?.code === 'upstream_rejected')
  const ready = !expired && (op.state === 'consented' || op.state === 'approved' || retry)
  if (op.state === 'submitted' || op.state === 'executing') return <p>Waiting for supplier confirmation…</p>
  if (op.state === 'failed' && !changeable) return <p>Reconcile the supplier response before making further changes.</p>
  return <fieldset className="space-y-3" disabled={save.isPending || save.isSuccess}>
    {pending ? <div className="flex flex-wrap gap-2">
      <Button size="sm" variant="danger" disabled={pending === 'execute' && !ready}
        onClick={() => save.mutate(pending)}>{confirmations[pending]}</Button>
      <Button size="sm" variant="ghost" onClick={() => { setPending(undefined); save.reset() }}>Back</Button>
    </div> : <>
      {op.state === 'awaiting_consent' && !expired && <ConsentForm record={save.mutate} />}
      {op.state === 'awaiting_approval' && !expired && <p>Waiting for independent manager approval.{' '}
        {canApprove && <Link className="text-accent underline" to="/ops/approvals">Review approvals</Link>}
      </p>}
      <div className="flex flex-wrap gap-2">
        {ready && <Button size="sm" onClick={() => setPending('execute')}>
          {retry ? 'Retry submission' : 'Execute'}
        </Button>}
        {op.state === 'confirmed' && <Button size="sm" onClick={() => save.mutate('verify')}>Verify receipt</Button>}
        {changeable && <>
          <Button size="sm" variant="secondary" onClick={() => setPending('requote')}>Requote</Button>
          <Button size="sm" variant="ghost" onClick={() => setPending('withdraw')}>Withdraw</Button>
        </>}
      </div>
    </>}
    {save.error && save.error.message !== op.last_error?.detail && <p role="alert">{save.error.message}</p>}
  </fieldset>
}

export function OperationsPanel({ ticketId, bookingRef }: Ticket) {
  const { canAct, canRead, scope } = useOperator()
  const query = useOperations(ticketId)
  const ops = query.data?.pages.flatMap(page => page.items) ?? []
  const now = useClock()
  if (!canRead) return null
  const key = [...scope, ticketId, bookingRef].join('/')
  return <Card>
    <CardHeader>
      <CardTitle>Operations</CardTitle>
      <Button size="sm" variant="ghost" disabled={query.isFetching} onClick={() => void query.refetch()}>
        <RefreshCw aria-hidden />Refresh operations
      </Button>
    </CardHeader>
    <CardContent className="space-y-4 text-sm">
      {query.error ? <p role="alert">{query.error.message}</p> : query.isPending ? <Skeleton className="h-16" /> : <>
        {!bookingRef ? <p className="text-muted">Link a booking to start an operation.</p> :
          canAct && <NewOperation key={key} ticketId={ticketId} bookingRef={bookingRef} now={now} />}
        {!ops.length && <p className="text-muted">No operations for this ticket.</p>}
        {ops.map(op => {
          const expired = op.state === 'expired' || Date.parse(op.quote.valid_until) <= now
          return <article className="space-y-3 border-t border-line pt-4" key={op.id}>
            <OperationDetails op={op} expired={expired} />
            {canAct && <Controls key={[key, op.quote.id, op.state].join('/')} op={op} expired={expired} />}
          </article>
        })}
        {query.hasNextPage && <Button variant="secondary" disabled={query.isFetching}
          onClick={() => void query.fetchNextPage()}>Load more operations</Button>}
      </>}
    </CardContent>
  </Card>
}
