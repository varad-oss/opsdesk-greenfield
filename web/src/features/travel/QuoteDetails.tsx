import { Badge, EntityRef, labelFor, MoneyText, policyLabel } from '@/design'
import type { Operation, Quote } from './ledger'

const format = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

export function QuoteDetails({ quote, expired }: { quote: Quote; expired: boolean }) {
  const { charge, refund, fees, waiver_applied } = quote.breakdown
  const checkIn = quote.params?.check_in
  return <section className="space-y-2 text-sm" aria-label="Quote details">
    <div className="flex flex-wrap items-center gap-2">
      <h3 className="font-semibold">{labelFor(quote.operation_type)}</h3>
      <EntityRef>{quote.booking_ref}</EntityRef>
      {typeof checkIn === 'string' && <Badge tone="info">New check-in · {checkIn}</Badge>}
    </div>
    <dl className="grid grid-cols-3 gap-2 rounded-md bg-sunken p-3">
      {([['Charge', charge], ['Refund', refund], ['Fees', fees]] as const).map(([label, amount]) =>
        <div key={label}><dt className="text-xs text-muted">{label}</dt>
          <dd className="break-words font-semibold"><MoneyText value={amount} /></dd></div>)}
    </dl>
    <p title={`Policy ${quote.policy_version}`}>{quote.policy_tier_label}</p>
    {waiver_applied && <p className="font-medium text-success">Waiver applied · {policyLabel(waiver_applied)}</p>}
    {quote.conditions_text && <p className="whitespace-pre-wrap">{quote.conditions_text}</p>}
    <p className={expired ? 'text-warning' : 'text-muted'}>{expired ? 'Quote expired' : 'Valid until'}{' '}
      <time dateTime={quote.valid_until}>{format.format(new Date(quote.valid_until))}</time>
    </p>
  </section>
}

export function consentRecorder(op: Operation) {
  return op.history?.findLast(entry => entry.state === 'consented')?.actor
}

export function OperationDetails({ op, expired }: { op: Operation; expired: boolean }) {
  const recorder = consentRecorder(op)
  return <div className="space-y-3 break-words text-sm">
    <div className="flex flex-wrap items-center gap-2">
      <Badge tone={op.state === 'verified' ? 'success' : op.state === 'failed' ? 'danger' : 'info'}>
        {labelFor(op.state)}</Badge>
      <span className="ml-auto text-muted">Opened by {op.created_by.display_name}</span>
    </div>
    <QuoteDetails quote={op.quote} expired={expired} />
    {op.consent_id && <p>The agency agreed{recorder && ', recorded by ' + recorder.display_name}.</p>}
    {op.approval_id && op.state === 'awaiting_approval' && <p>A manager’s approval is needed before it goes to the supplier.</p>}
    {op.external_ref && <p>Supplier reference · {op.external_ref}</p>}
    {op.refund_ref && <p>Refund reference · {op.refund_ref}</p>}
    {op.last_error && <p className="text-danger">{op.last_error.detail}</p>}
    <details className="text-muted">
      <summary className="cursor-pointer">History{op.attempts > 0 && ` · sent to the supplier ${op.attempts} ${op.attempts === 1 ? 'time' : 'times'}`}</summary>
      <ol className="mt-2 space-y-2 border-l border-line pl-3">
        {op.history?.map((entry, i) => <li key={i}>
          <span className="font-medium text-ink">{labelFor(entry.state)}</span>
          {' · '}{entry.actor.display_name} · <time dateTime={entry.at}>{format.format(new Date(entry.at))}</time>
          {entry.note && <p>{entry.note}</p>}
        </li>)}
      </ol>
    </details>
  </div>
}
