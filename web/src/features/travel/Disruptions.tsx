import { useQuery } from '@tanstack/react-query'
import { ChevronDown, RefreshCw } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api } from '@/api/client'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, EmptyState, Input, Skeleton, SourceChip } from '@/design'
import { BulkPlanPanel } from '@/features/assist'
import { BookingContextCard } from './Bookings'
import { labels, useDisruptions, type Disruption } from './useDisruptions'

function timestamp(value: string) {
  return new Date(value).toLocaleString('en-GB', { timeZone: 'UTC', dateStyle: 'medium', timeStyle: 'short' })
}

function Impact({ alert, canPlan, scope }: {
  alert: Disruption
  canPlan: boolean
  scope: ReturnType<typeof useDisruptions>['scope']
}) {
  const [showPlan, setShowPlan] = useState(false)
  const [expanded, setExpanded] = useState<string>()
  const [filter, setFilter] = useState('')
  const refs = alert.affected_booking_refs.filter(ref => ref.toUpperCase().includes(filter.trim().toUpperCase()))
  const advisories = useQuery({
    queryKey: [...scope, 'advisories'],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/travel/advisories', { signal })).data,
    enabled: alert.kind !== 'flight_cancellations',
    refetchInterval: 60_000,
  })
  const advisory = advisories.data?.find(a => alert.source_refs.some(source => source.ref === a.source.ref))
  return <div className="min-w-0 space-y-4">
    <Card>
      <CardHeader>
        <CardTitle>{alert.airports.join(' / ')}</CardTitle>
        <Badge tone="warning">{labels[alert.kind]}</Badge>
      </CardHeader>
      <CardContent className="space-y-3">
        {advisory && <div>
          <h2 className="font-semibold">{advisory.title}</h2>
          <p className="mt-1 text-sm">{advisory.summary}</p>
          <p className="mt-1 text-xs text-muted">{advisory.issuer}</p>
        </div>}
        {alert.kind === 'flight_cancellations' &&
          <p className="text-sm">At least three flights were reported cancelled at this airport in six hours.</p>}
        <div className="space-y-1 text-sm">
          <p>{timestamp(alert.window_from)} – {timestamp(alert.window_to)} UTC</p>
          <p className="text-xs text-muted">Detected {timestamp(alert.detected_at)} UTC</p>
        </div>
        <div className="flex flex-wrap gap-2">{alert.source_refs.map(s =>
          <SourceChip key={s.kind + s.ref} source={s} />)}</div>
      </CardContent>
    </Card>
    <section className="space-y-3">
      <h2 className="font-semibold">Affected bookings ({alert.affected_booking_refs.length})</h2>
      {alert.affected_booking_refs.length > 0 && <Input type="search" aria-label="Filter affected bookings"
        placeholder="Filter by booking reference" value={filter} onChange={event => setFilter(event.target.value)} />}
      {!refs.length ? <EmptyState title={filter ? 'No matching bookings' : 'No confirmed bookings affected'} /> :
        <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
          {refs.map(ref => <li key={ref}>
            <button type="button" aria-expanded={expanded === ref}
              className="flex w-full items-center justify-between p-4 font-mono text-sm hover:bg-sunken"
              onClick={() => setExpanded(expanded === ref ? undefined : ref)}>
              {ref}<ChevronDown aria-hidden className={expanded === ref ? 'size-4 rotate-180' : 'size-4'} />
            </button>
            {expanded === ref && <div className="p-3 pt-0"><BookingContextCard bookingRef={ref} /></div>}
          </li>)}
        </ul>}
    </section>
    {canPlan && <details onToggle={event => setShowPlan(event.currentTarget.open)}>
      <summary className="cursor-pointer font-semibold">View bulk plan</summary>
      {showPlan && <BulkPlanPanel disruptionId={alert.id} />}
    </details>}
  </div>
}

export function DisruptionsPage() {
  const [params] = useSearchParams()
  const { staff, role, scope, query, alerts } = useDisruptions()
  const id = params.get('disruption')
  const selected = id ? alerts.find(a => a.id === id) : alerts[0]
  if (!staff) return null
  return <div className="max-w-[75rem] space-y-5">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 className="text-xl font-[650] tracking-tight sm:text-2xl">Disruptions</h1>
        <p className="text-sm text-muted">Active airport alerts · Updates every minute</p>
      </div>
      <Button variant="secondary" disabled={query.isFetching} onClick={() => void query.refetch()}>
        <RefreshCw aria-hidden />Refresh
      </Button>
    </header>
    {query.isPending ? <Skeleton className="h-40" /> :
      query.error ? <p role="alert">{query.error.message}</p> :
      !alerts.length ? <EmptyState title="No active disruptions" /> :
      <div className="grid items-start gap-5 md:grid-cols-[16rem_minmax(0,1fr)]">
        <nav aria-label="Active disruptions" className="space-y-2">
          {alerts.map(alert => <Link key={alert.id} to={'?disruption=' + encodeURIComponent(alert.id)}
            aria-current={alert.id === selected?.id ? 'page' : undefined}
            className="block rounded-lg border border-line bg-surface p-4 hover:border-accent aria-[current=page]:border-accent aria-[current=page]:bg-accent-soft">
            <span className="font-semibold">{alert.airports.join(' / ')}</span>
            <span className="block text-sm">{labels[alert.kind]}</span>
            <span className="mt-2 block text-xs text-muted">{alert.affected_booking_refs.length} affected</span>
          </Link>)}
        </nav>
        {selected ? <Impact key={selected.id} alert={selected} scope={scope}
          canPlan={role === 'ops_lead' || role === 'escalation_manager'} /> :
          <EmptyState title="This disruption is no longer active">Select another alert.</EmptyState>}
      </div>}
  </div>
}
