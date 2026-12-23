import { BadgeIndianRupee } from 'lucide-react'
import { Link } from 'react-router'
import { Badge, type Tone, Disclosure, EmptyState, labelFor, MoneyText, PageContainer, PageHeader, Skeleton } from '@/design'
import { formatDay, isOverdue, type Refund, useNow, useRefunds } from './api'

const TONE: Record<Refund['status'], Tone> = {
  initiated: 'info',
  pending_supplier: 'warning',
  processing: 'info',
  completed: 'success',
  failed: 'danger',
}

const DESTINATION: Record<Refund['destination'], string> = {
  agency_wallet: 'Agency wallet',
  credit_line: 'Credit line',
  original_method: 'Original payment method',
  credit_note: 'Credit note',
}

/** Every refund the agency is owed or has received, overdue ones first. */
export function RefundsPage() {
  const refunds = useRefunds()
  const now = useNow()
  const sorted = [...(refunds.data ?? [])].sort(
    (a, b) => Number(isOverdue(b, now)) - Number(isOverdue(a, now)) || (b.expected_by ?? '').localeCompare(a.expected_by ?? ''),
  )
  return (
    <PageContainer size="wide" className="space-y-5">
      <PageHeader title="Refunds" description="Money on its way back to you, and where each refund stands." />
      {refunds.isPending && <Skeleton className="h-40" />}
      {refunds.isError && <p role="alert">{refunds.error.message}</p>}
      {refunds.data?.length === 0 && (
        <EmptyState title="No refunds yet" icon={BadgeIndianRupee}>
          When a cancellation or a change returns money, its refund appears here.
        </EmptyState>
      )}
      {sorted.length > 0 && (
        <ul className="space-y-3" aria-label="Refunds">
          {sorted.map((refund) => (
            <RefundRow key={refund.id} refund={refund} overdue={isOverdue(refund, now)} />
          ))}
        </ul>
      )}
    </PageContainer>
  )
}

function RefundRow({ refund, overdue }: { refund: Refund; overdue: boolean }) {
  return (
    <li className="rounded-lg border border-line bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold tabular-nums">{refund.refund_ref}</span>
            <Badge tone={TONE[refund.status]}>{labelFor(refund.status)}</Badge>
            {overdue && <Badge tone="danger">Overdue</Badge>}
          </div>
          <p className="text-sm text-muted">
            For booking{' '}
            <Link
              to={`/agency/bookings/${encodeURIComponent(refund.booking_ref)}`}
              className="text-accent tabular-nums underline underline-offset-2"
            >
              {refund.booking_ref}
            </Link>{' '}
            · to your {DESTINATION[refund.destination].toLowerCase()}
          </p>
        </div>
        <div className="text-right">
          <MoneyText value={refund.amount} className="text-lg font-semibold" />
          <p className={overdue ? 'text-sm font-medium text-danger' : 'text-sm text-muted'}>
            {refund.status === 'completed' ? 'Arrived' : `Expected by ${formatDay(refund.expected_by)}`}
          </p>
        </div>
      </div>
      {refund.history.length > 0 && (
        <Disclosure title="History" count={refund.history.length} className="mt-3">
          <ol className="space-y-2 border-l border-line pl-4 text-sm">
            {refund.history.map((event) => (
              <li key={`${event.at}-${event.status}`}>
                <p className="text-ink">{event.note}</p>
                <p className="text-xs text-muted">
                  {labelFor(event.status)} · {formatDay(event.at)}
                </p>
              </li>
            ))}
          </ol>
        </Disclosure>
      )}
    </li>
  )
}
