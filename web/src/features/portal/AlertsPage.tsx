import { CloudLightning } from 'lucide-react'
import { Link } from 'react-router'
import { Badge, Button, EmptyState, labelFor, PageContainer, PageHeader, Skeleton, type Tone } from '@/design'
import { type Advisory, bookingsTouchedBy, formatDay, useAdvisories, useBookings } from './api'

const SEVERITY: Record<Advisory['severity'], { tone: Tone; label: string; rank: number }> = {
  critical: { tone: 'danger', label: 'Critical', rank: 0 },
  warning: { tone: 'warning', label: 'Warning', rank: 1 },
  info: { tone: 'info', label: 'Information', rank: 2 },
}

/** Official travel advisories in force, with the agency's own bookings each one may touch. */
export function AlertsPage() {
  const advisories = useAdvisories()
  const bookings = useBookings()
  const sorted = [...(advisories.data ?? [])].sort((a, b) => SEVERITY[a.severity].rank - SEVERITY[b.severity].rank)
  return (
    <PageContainer size="wide" className="space-y-5">
      <PageHeader
        title="Travel alerts"
        description="Advisories in force that may disrupt travel, and which of your bookings they reach."
      />
      {advisories.isPending && <Skeleton className="h-40" />}
      {advisories.isError && <p role="alert">{advisories.error.message}</p>}
      {advisories.data?.length === 0 && (
        <EmptyState title="No travel alerts in force" icon={CloudLightning}>
          When an airport, airspace or region is disrupted, the advisory appears here.
        </EmptyState>
      )}
      {sorted.map((advisory) => {
        const severity = SEVERITY[advisory.severity]
        const touched = bookingsTouchedBy(advisory, bookings.data ?? [])
        return (
          <article key={advisory.id} className="space-y-3 rounded-lg border border-line bg-surface p-4">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={severity.tone}>{severity.label}</Badge>
              <span className="text-xs text-muted">
                {labelFor(advisory.region)}
                {advisory.airports.length > 0 && ` · ${advisory.airports.join(', ')}`}
              </span>
            </div>
            <div>
              <h2 className="text-base font-semibold text-ink">{advisory.title}</h2>
              <p className="mt-1 text-sm text-muted">{advisory.summary}</p>
            </div>
            <p className="text-xs text-muted">
              {advisory.issuer} · in force {formatDay(advisory.valid_from)} to {formatDay(advisory.valid_to)}
            </p>
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3">
              <div className="text-sm">
                {bookings.isPending ? (
                  <span className="text-muted">Checking your bookings…</span>
                ) : bookings.isError ? (
                  <span role="alert" className="text-danger">
                    Could not check your bookings: {bookings.error.message}
                  </span>
                ) : touched.length === 0 ? (
                  <span className="text-muted">None of your bookings are in this region.</span>
                ) : (
                  <span>
                    Your bookings here:{' '}
                    {touched.map((booking, index) => (
                      <span key={booking.id}>
                        {index > 0 && ', '}
                        <Link
                          to={`/agency/bookings/${encodeURIComponent(booking.booking_ref)}`}
                          className="font-medium text-accent tabular-nums underline underline-offset-2"
                        >
                          {booking.booking_ref} ({booking.lead_traveller})
                        </Link>
                      </span>
                    ))}
                  </span>
                )}
              </div>
              <Button asChild variant="secondary" size="sm">
                <Link to="/agency/assist">Ask the assistant</Link>
              </Button>
            </div>
          </article>
        )
      })}
    </PageContainer>
  )
}
