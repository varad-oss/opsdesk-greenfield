import { useMutation } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, Clock, ShieldAlert, XCircle } from 'lucide-react'
import { ApiError } from '@/api/client'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, cn, MoneyText } from '@/design'
import { submitConsent } from './api'
import type { ConsentRequest, Money, Operation } from './types'

type Props = {
  consent: ConsentRequest
  operation?: Operation
  singlePending?: boolean
  onUpdated?: (updated: ConsentRequest) => void
}

const OP_LABELS: Record<string, string> = {
  cancel_booking: 'Cancel booking',
  cancel_item: 'Cancel item',
  change_dates: 'Change dates',
  change_room: 'Change room',
  name_correction: 'Name correction',
  apply_waiver: 'Apply waiver',
  issue_credit: 'Issue credit',
}

function isMoney(value: unknown): value is Money {
  return (
    typeof value === 'object' &&
    value !== null &&
    'amount_minor' in value &&
    typeof (value as { amount_minor: unknown }).amount_minor === 'number'
  )
}

export function ConsentCard({ consent, operation, singlePending = false, onUpdated }: Props) {
  const mutation = useMutation({
    mutationFn: (decision: 'approved' | 'declined') =>
      submitConsent(consent.session_id, {
        consent_request_id: consent.id,
        quote_hash: consent.quote_hash,
        decision,
      }),
    onSuccess: (updated) => {
      onUpdated?.(updated)
    },
  })

  const quote = operation?.quote.quote_hash === consent.quote_hash ? operation.quote : undefined
  const bookingRef = quote?.booking_ref ?? operation?.booking_ref
  const shortHash = consent.quote_hash.slice(-8)
  const opType = quote?.operation_type ?? operation?.type
  const opLabel = opType ? (OP_LABELS[opType] ?? opType) : 'Operation'
  const isSuperseded = consent.state === 'superseded'
  const isExpired = consent.state === 'expired'

  return (
    <Card
      data-consent-state={consent.state}
      className={cn(
        isSuperseded
          ? 'border-line bg-sunken/60 opacity-85'
          : isExpired
            ? 'border-danger/60 bg-surface'
            : consent.state === 'approved'
              ? 'border-success/60 bg-surface'
              : consent.state === 'declined'
                ? 'border-line bg-surface'
                : 'border-warning bg-surface',
      )}
    >
      <CardHeader className="pb-2">
        <div className="flex items-center gap-2">
          <ShieldAlert
            aria-hidden
            className={cn(
              'size-4',
              consent.state === 'approved'
                ? 'text-success'
                : isExpired || consent.state === 'declined'
                  ? 'text-danger'
                  : 'text-warning',
            )}
          />
          <CardTitle className={cn(isSuperseded && 'line-through text-muted')}>
            Consent required · {opLabel}
          </CardTitle>
        </div>
        <Badge
          tone={
            consent.state === 'approved'
              ? 'ok'
              : consent.state === 'pending' || isSuperseded
                ? 'warn'
                : 'danger'
          }
        >
          {consent.state}
        </Badge>
      </CardHeader>

      <CardContent className="space-y-3 pt-2">
        {isSuperseded && (
          <div
            role="alert"
            className="flex items-center gap-2 rounded-md border border-warning bg-warning-soft px-3 py-2 text-xs font-medium text-warning"
          >
            <AlertTriangle aria-hidden className="size-4 shrink-0" />
            <span>Replaced by a new quote. The quote changed — please review again.</span>
          </div>
        )}

        {isExpired && (
          <div
            role="alert"
            className="flex items-center gap-2 rounded-md border border-danger bg-danger/10 px-3 py-2 text-xs font-medium text-danger"
          >
            <Clock aria-hidden className="size-4 shrink-0" />
            <span>This quote has expired. Ask for an updated quote to proceed.</span>
          </div>
        )}

        {consent.state === 'approved' && (
          <div
            role="status"
            className="flex items-center gap-2 rounded-md bg-success-soft px-3 py-1.5 text-xs font-medium text-success"
          >
            <CheckCircle2 aria-hidden className="size-4 shrink-0" />
            <span>Consent approved for quote {shortHash}.</span>
          </div>
        )}

        {consent.state === 'declined' && (
          <div
            role="status"
            className="flex items-center gap-2 rounded-md bg-sunken px-3 py-1.5 text-xs font-medium text-muted"
          >
            <XCircle aria-hidden className="size-4 shrink-0" />
            <span>Consent declined — no booking change was made.</span>
          </div>
        )}

        <p className={cn('text-sm text-ink', isSuperseded && 'line-through text-muted')}>
          {consent.summary_text}
        </p>

        <dl
          className={cn(
            'grid grid-cols-2 gap-x-4 gap-y-2 rounded-md bg-sunken p-3 text-xs sm:grid-cols-3',
            isSuperseded && 'line-through text-muted',
          )}
        >
          {bookingRef && (
            <div>
              <dt className="text-muted">Booking</dt>
              <dd className="font-medium text-ink">{bookingRef}</dd>
            </div>
          )}
          {quote && (
            <>
              <div>
                <dt className="text-muted">Items</dt>
                <dd className="font-medium text-ink">{quote.item_ids.join(', ') || '—'}</dd>
              </div>
              <div>
                <dt className="text-muted">Policy tier</dt>
                <dd className="font-medium text-ink">
                  {quote.policy_tier_label} ({quote.policy_version})
                </dd>
              </div>
            </>
          )}
          <div>
            <dt className="text-muted">Charge</dt>
            <dd className="font-semibold text-ink">
              <MoneyText value={quote ? quote.breakdown.charge : consent.charge} />
            </dd>
          </div>
          {quote && (
            <>
              <div>
                <dt className="text-muted">Refund initiated on approval</dt>
                <dd className="font-semibold text-success">
                  <MoneyText value={quote.breakdown.refund} />
                </dd>
              </div>
              <div>
                <dt className="text-muted">Fees</dt>
                <dd className="font-medium text-ink">
                  <MoneyText value={quote.breakdown.fees} />
                </dd>
              </div>
              <div>
                <dt className="text-muted">Quote valid until</dt>
                <dd className="font-medium text-ink">{new Date(quote.valid_until).toLocaleString('en-IN')}</dd>
              </div>
            </>
          )}
          <div>
            <dt className="text-muted">Quote hash</dt>
            <dd className="font-mono font-medium text-ink">{shortHash}</dd>
          </div>
        </dl>

        {quote?.conditions_text && (
          <div className="rounded-md border border-line bg-canvas p-2.5 text-xs">
            <p className="font-medium text-muted">Supplier conditions</p>
            <p className="mt-1 whitespace-pre-wrap text-ink">{quote.conditions_text}</p>
          </div>
        )}

        {(consent.conditions_offered?.length ?? 0) > 0 && (
          <div className="rounded-md border border-line bg-canvas p-2.5 text-xs">
            <p className="font-medium text-muted">Conditions</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-4 text-ink">
              {(consent.conditions_offered ?? []).map((cond, idx) => (
                <li key={`${cond.type}-${idx}`}>
                  <span className="font-medium">{cond.type.replaceAll('_', ' ')}:</span>{' '}
                  {isMoney(cond.value) ? (
                    <MoneyText value={cond.value} />
                  ) : cond.value ? (
                    String(cond.value)
                  ) : (
                    'Required'
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}

        {mutation.isError && (
          <p role="alert" className="text-xs text-danger">
            {mutation.error instanceof ApiError
              ? mutation.error.problem.detail
              : mutation.error instanceof Error
                ? mutation.error.message
                : 'Could not submit decision.'}
          </p>
        )}

        {consent.state === 'pending' && (
          <div className="space-y-1.5 pt-1">
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="primary"
                size="sm"
                disabled={mutation.isPending}
                onClick={() => mutation.mutate('approved')}
              >
                <CheckCircle2 aria-hidden /> Approve
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={mutation.isPending}
                onClick={() => mutation.mutate('declined')}
              >
                <XCircle aria-hidden /> Decline
              </Button>
            </div>
            {singlePending && (
              <p className="text-xs text-muted">
                You can also reply &ldquo;yes&rdquo; in chat to approve this quote, or &ldquo;no&rdquo; to decline.
              </p>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  )
}
