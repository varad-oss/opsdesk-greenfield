import { TriangleAlert, ChevronRight } from 'lucide-react'
import { Link, useMatch } from 'react-router'
import { labels, useDisruptions } from './useDisruptions'

function Alerts({ bookingRef }: { bookingRef?: string }) {
  const { alerts } = useDisruptions()
  const relevant = bookingRef ? alerts.filter(a => a.affected_booking_refs.includes(bookingRef)) : alerts
  if (!relevant.length) return null
  return <aside aria-label="Active disruptions" className="rounded-md bg-warning-soft text-sm">
    {relevant.map(alert => (
      <Link key={alert.id} to={'/ops/disruptions?disruption=' + encodeURIComponent(alert.id)}
        className="flex items-center gap-2 p-3 font-medium hover:underline">
        <TriangleAlert aria-hidden className="size-4 shrink-0 text-warning" />
        {alert.airports.join(' / ')} · {labels[alert.kind]}
        <ChevronRight aria-hidden className="ml-auto size-4" />
      </Link>
    ))}
  </aside>
}

export const DisruptionBanner = (_: Record<string, never>) => <Alerts />
export function BookingAlert({ bookingRef }: { bookingRef: string }) {
  const insideDisruption = useMatch('/ops/disruptions')
  return insideDisruption ? null : <Alerts bookingRef={bookingRef} />
}
