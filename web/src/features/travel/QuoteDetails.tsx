import { Badge, MoneyText } from '@/design'
import type { Operation, Quote } from './ledger'

const format = new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'medium', timeZone: 'UTC' })

export function QuoteDetails({ quote, expired }: { quote: Quote; expired: boolean }) {
  const { charge, refund, fees, waiver_applied } = quote.breakdown
  const checkIn = quote.params?.check_in
  return <section className="space-y-2 text-sm" aria-label="Quote details">
    <div className="flex flex-wrap items-center gap-2">
      <h3 className="font-semibold capitalize">{quote.operation_type.replaceAll('_', ' ')}</h3>
      <span className="font-mono text-xs">{quote.booking_ref}</span>
      {typeof checkIn === 'string' && <Badge tone="accent">New check-in · {checkIn}</Badge>}
    </div>
    <dl className="grid grid-cols-3 gap-2 rounded-md bg-sunken p-3">
      {([['Charge', charge], ['Refund', refund], ['Fees', fees]] as const).map(([label, amount]) =>
        <div key={label}><dt className="text-xs text-muted">{label}</dt>
          <dd className="break-words font-semibold"><MoneyText value={amount} /></dd></div>)}
    </dl>
    <p>{quote.policy_tier_label} · {quote.policy_version}</p>
    {waiver_applied && <p className="font-medium text-success">Waiver applied · {waiver_applied}</p>}
    {quote.conditions_text && <p className="whitespace-pre-wrap">{quote.conditions_text}</p>}
    <p className={expired ? 'text-warning' : 'text-muted'}>{expired ? 'Quote expired' : 'Valid until'}{' '}
      <time dateTime={quote.valid_until}>{format.format(new Date(quote.valid_until))} UTC</time>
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
      <Badge tone={op.state === 'verified' ? 'ok' : op.state === 'failed' ? 'danger' : 'accent'}
        className="capitalize">{op.state.replaceAll('_', ' ')}</Badge>
      <span className="font-mono text-xs text-muted">{op.id}</span>
      <span className="ml-auto text-muted">Opened by {op.created_by.display_name}</span>
    </div>
    <QuoteDetails quote={op.quote} expired={expired} />
    {op.consent_id && <p>Agency decision recorded{recorder && ' by ' + recorder.display_name} · {op.consent_id}</p>}
    {op.approval_id && <p>Manager review · {op.approval_id}</p>}
    {op.external_ref && <p>Supplier reference · {op.external_ref}</p>}
    {op.refund_ref && <p>Refund reference · {op.refund_ref}</p>}
    {op.last_error && <p className="text-danger">{op.last_error.detail}</p>}
    <details className="text-muted">
      <summary className="cursor-pointer">Operation history · {op.attempts} submission attempts</summary>
      <ol className="mt-2 space-y-2 border-l border-line pl-3">
        {op.history?.map((entry, i) => <li key={i}>
          <span className="font-medium capitalize text-ink">{entry.state.replaceAll('_', ' ')}</span>
          {' · '}{entry.actor.display_name} · <time dateTime={entry.at}>{format.format(new Date(entry.at))} UTC</time>
          {entry.note && <p>{entry.note}</p>}
        </li>)}
      </ol>
    </details>
  </div>
}
