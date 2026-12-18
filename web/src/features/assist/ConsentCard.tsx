import { useMutation } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, ShieldAlert, XCircle } from 'lucide-react'
import { ApiError } from '@/api/client'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, MoneyText } from '@/design'
import { submitConsent } from './api'
import type { ConsentRequest, Operation } from './types'

type Props = {
  consent: ConsentRequest
  operation?: Operation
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

export function ConsentCard({ consent, operation, onUpdated }: Props) {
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

  const quote = operation?.quote
  const shortHash = consent.quote_hash.slice(-8)
  const opLabel = quote ? (OP_LABELS[quote.operation_type] ?? quote.operation_type) : 'Operation'

  return (
    <Card className="border-warn bg-surface">
      <CardHeader className="pb-2">
        <div className="flex items-center gap-2">
          <ShieldAlert aria-hidden className="size-4 text-warn" />
          <CardTitle>Consent required · {opLabel}</CardTitle>
        </div>
        <Badge
          tone={
            consent.state === 'approved'
              ? 'ok'
              : consent.state === 'pending'
                ? 'warn'
                : consent.state === 'superseded'
                  ? 'warn'
                  : 'danger'
          }
        >
          {consent.state}
        </Badge>
      </CardHeader>

      <CardContent className="space-y-3 pt-2">
        {consent.state === 'superseded' && (
          <div
            role="alert"
            className="flex items-center gap-2 rounded-md border border-warn bg-warn-soft px-3 py-2 text-xs font-medium text-warn"
          >
            <AlertTriangle aria-hidden className="size-4 shrink-0" />
            <span>The quote changed — please review again</span>
          </div>
        )}

        <p className="text-sm text-ink">{consent.summary_text}</p>

        <dl className="grid grid-cols-2 gap-x-4 gap-y-2 rounded-md bg-sunken p-3 text-xs sm:grid-cols-3">
          {quote && (
            <>
              <div>
                <dt className="text-muted">Booking</dt>
                <dd className="font-medium text-ink">{quote.booking_ref}</dd>
              </div>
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
                <dd className="font-semibold text-ok">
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
            <p className="mt-1 text-ink">{quote.conditions_text}</p>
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
          <div className="flex flex-wrap items-center gap-2 pt-1">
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
        )}
      </CardContent>
    </Card>
  )
}
