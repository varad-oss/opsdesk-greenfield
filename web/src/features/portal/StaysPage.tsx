import { BedDouble } from 'lucide-react'
import { Badge, EmptyState, labelFor, PageContainer, PageHeader, Panel, Section, Skeleton } from '@/design'
import { type Stay, today, useNow, useSupplierStays } from './api'

const dayLabel = (iso: string) =>
  new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-GB', { timeZone: 'UTC', weekday: 'short', day: 'numeric', month: 'short' })

/** One stay as the front desk reads it: guests, dates, room. */
export function StayList({ stays, label }: { stays: Stay[]; label: string }) {
  return (
    <Panel>
      <ul aria-label={label}>
        {stays.map((stay) => (
          <li
            key={stay.item_id}
            className="grid gap-x-4 gap-y-1 border-t border-line px-4 py-3 first:border-t-0 sm:grid-cols-[minmax(0,1fr)_auto]"
          >
            <div className="min-w-0">
              <p className="font-medium text-ink">{stay.guests.join(', ')}</p>
              <p className="text-sm text-muted">
                {stay.room_type} · {stay.board}
              </p>
            </div>
            <div className="text-sm sm:text-right">
              <p className="text-ink tabular-nums">
                {dayLabel(stay.check_in)} to {dayLabel(stay.check_out)} · {stay.nights}{' '}
                {stay.nights === 1 ? 'night' : 'nights'}
              </p>
              <p className="flex items-center gap-2 text-xs text-muted sm:justify-end">
                <span className="tabular-nums">{stay.booking_ref}</span>
                {stay.status !== 'confirmed' && (
                  <Badge tone={stay.status === 'cancelled' ? 'neutral' : 'warning'}>{labelFor(stay.status)}</Badge>
                )}
              </p>
            </div>
          </li>
        ))}
      </ul>
    </Panel>
  )
}

/** Who is in the hotel tonight, who arrives next, and what is past, for the hotel's own property only. */
export function StaysPage() {
  const stays = useSupplierStays()
  const date = today(useNow())
  const all = stays.data ?? []
  const live = all.filter((stay) => stay.status !== 'cancelled')
  const staying = live.filter((stay) => stay.check_in <= date && date < stay.check_out)
  const arriving = live.filter((stay) => stay.check_in > date)
  const past = all
    .filter((stay) => stay.status === 'cancelled' || stay.check_out <= date)
    .sort((a, b) => b.check_in.localeCompare(a.check_in))

  return (
    <PageContainer size="wide" className="space-y-8">
      <PageHeader
        title="Stays"
        description="Guests booked at your property through TBO, from every agency. Prices stay with the agency."
      />
      {stays.isError && <p role="alert">{stays.error.message}</p>}
      {stays.isPending ? (
        <Skeleton className="h-40" />
      ) : all.length === 0 ? (
        <EmptyState title="No stays booked yet" icon={BedDouble}>
          Stays booked at your property appear here.
        </EmptyState>
      ) : (
        <>
          <Section title="Staying now" id="stays-now">
            {staying.length ? (
              <StayList stays={staying} label="Staying now" />
            ) : (
              <p className="text-sm text-muted">No guests in house today.</p>
            )}
          </Section>
          <Section title="Arriving" id="stays-arriving">
            {arriving.length ? (
              <StayList stays={arriving} label="Arriving" />
            ) : (
              <p className="text-sm text-muted">No arrivals booked.</p>
            )}
          </Section>
          {past.length > 0 && (
            <Section title="Past and cancelled" id="stays-past">
              <StayList stays={past} label="Past and cancelled" />
            </Section>
          )}
        </>
      )}
    </PageContainer>
  )
}
