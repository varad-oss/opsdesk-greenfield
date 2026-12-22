import { useQuery } from '@tanstack/react-query'
import { CalendarDays, Hotel } from 'lucide-react'
import { useState, useSyncExternalStore } from 'react'
import { api } from '@/api/client'
import type { components } from '@/api/generated/travel'
import { getSession, onSessionChange } from '@/api/session'
import { Button, MoneyText, Skeleton, SourceChip } from '@/design'

type Kind = components['schemas']['Alternative']['kind']

export function StayOptions({ bookingRef }: { bookingRef: string }) {
  const user = useSyncExternalStore(onSessionChange, getSession)?.principal
  const [kind, setKind] = useState<Kind>()
  const hotels = kind === 'alternative_hotel'
  const { data, error, isPending, isFetching, refetch } = useQuery({
    queryKey: ['travel', user?.role, user?.user_id, user?.agency_id, 'options', bookingRef, kind],
    enabled: !!user && !!kind,
    queryFn: async ({ signal }) => (await api.GET('/api/v1/travel/bookings/{booking_ref}/alternatives', {
      params: { path: { booking_ref: bookingRef }, query: { kind } }, signal,
    })).data,
    refetchInterval: 60_000,
  })
  const offers = data?.filter(offer => offer.available)
  function toggle(choice: Kind) {
    setKind(current => current === choice ? undefined : choice)
  }
  return <section className="space-y-3 border-t border-line pt-3 text-sm" aria-label="Stay options">
    <div className="flex flex-wrap gap-2">
      <Button size="sm" variant={hotels ? 'primary' : 'secondary'} aria-expanded={hotels}
        onClick={() => toggle('alternative_hotel')}><Hotel aria-hidden />Compare hotels</Button>
      <Button size="sm" variant={kind === 'date_change' ? 'primary' : 'secondary'}
        aria-expanded={kind === 'date_change'} onClick={() => toggle('date_change')}>
        <CalendarDays aria-hidden />Check next night
      </Button>
    </div>
    {kind && <div aria-live="polite" className="space-y-3">
      {isPending ? <Skeleton className="h-24" /> : error ?
        <div role="alert" className="space-y-2">
          <p>{error.message}</p>
          <Button variant="secondary" size="sm" disabled={isFetching} onClick={() => void refetch()}>Retry</Button>
        </div> : !offers?.length ?
        <p>{hotels ? 'No other hotels available for this stay.' : 'No same-rate move available for the next night.'}</p> :
        <>
          <p className="text-xs text-muted">Compared with the booked stay, before any cancellation fees.</p>
          <ul className="divide-y divide-line rounded-md border border-line">
            {offers.map(offer => {
              const difference = offer.price_difference
              const expiry = new Date(offer.valid_until).toLocaleString('en-GB', {
                dateStyle: 'medium', timeStyle: 'short', timeZone: 'UTC',
              })
              return <li className="space-y-2 p-3" key={offer.source.ref}>
                <p className="font-medium">{offer.description}</p>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  {difference.amount_minor === 0 ? <strong className="text-success">Same price</strong> :
                    <span>{difference.amount_minor < 0 ? 'Lower price' : 'Higher price'} · <MoneyText
                      value={difference} className="font-semibold" /></span>}
                  <SourceChip source={offer.source} />
                </div>
                <p className="text-xs text-muted">Valid until <time dateTime={offer.valid_until}>{expiry} UTC</time></p>
              </li>
            })}
          </ul>
          <p className="text-xs text-muted">Comparison only. Your reservation is unchanged.</p>
        </>}
    </div>}
  </section>
}
