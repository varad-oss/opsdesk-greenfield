import { useQuery } from '@tanstack/react-query'
import { CalendarDays, ChevronRight, Search, Users } from 'lucide-react'
import { useState, useSyncExternalStore } from 'react'
import { Link, useParams } from 'react-router'
import { api } from '@/api/client'
import type { components } from '@/api/generated/travel'
import { getSession, onSessionChange } from '@/api/session'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, EmptyState, EntityRef, Input, labelFor, MoneyText, PageHeader, Skeleton, SourceChip } from '@/design'
import { BookingAlert } from './Alerts'
import { PolicyLookup } from './PolicyLookup'
import { useClock } from './ledger'
import { StayOptions } from './StayOptions'

type Booking = components['schemas']['Booking']
type Policy = components['schemas']['CancellationPolicy']

function useScope() {
  const user = useSyncExternalStore(onSessionChange, getSession)?.principal
  return [user?.role, user?.user_id, user?.agency_id]
}

function StayStatus({ booking }: { booking: Booking }) {
  return <Badge tone={booking.status === 'confirmed' ? 'success' : 'neutral'}>
    {labelFor(booking.status)}
  </Badge>
}

function dateLabel(iso?: string | null) {
  return iso ? new Date(iso).toLocaleDateString('en-GB', { timeZone: 'UTC', dateStyle: 'medium' }) : 'Unscheduled'
}

function DeadlineCountdown({ deadline }: { deadline: number }) {
  const remaining = Math.ceil((deadline - useClock()) / 60000)
  if (remaining <= 0) return <span className="block">Deadline passed</span>
  return <span className="block font-medium text-ink">
    {Math.floor(remaining / 60)}h {remaining % 60}m until the deadline
  </span>
}

function PolicyDetails({ policy }: { policy: Policy }) {
  const deadline = new Date(policy.lcd_at)
  const local = deadline.toLocaleString('en-GB', { timeZone: policy.timezone, dateStyle: 'medium', timeStyle: 'short' })
  return (
    <section className="space-y-3 border-t border-line pt-4 @2xl:border-t-0 @2xl:pt-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">Cancellation policy</h3>
        <SourceChip source={policy.source} />
      </div>
      <p className="text-muted">
        Free cancellation deadline <time className="font-medium text-ink" dateTime={policy.lcd_at}>{local}</time>
        {' '}({policy.timezone})<br />{deadline.toUTCString()}
        <DeadlineCountdown deadline={deadline.getTime()} />
      </p>
      <ol className="divide-y divide-line overflow-hidden rounded-md border border-line">
        {policy.tiers.map((tier, i) => {
          const active = policy.current_tier_index === i
          const from = tier.from_hours_before_check_in
          const to = tier.to_hours_before_check_in
          const period = policy.tiers.length === 1 ? 'At all times' : i === 0 ? 'Over ' + to + ' hours'
            : to == null ? from + ' hours or less' : 'Over ' + to + ' to ' + from + ' hours'
          return (
            <li key={i} aria-current={active || undefined}
              className={'flex flex-wrap items-center gap-2 px-3 py-2 ' + (active ? 'bg-accent-soft text-accent-strong' : '')}>
              <span>{period} before check-in</span>
              {active && <Badge tone="accent">Current</Badge>}
              <strong className="ml-auto font-medium">{tier.label}</strong>
            </li>
          )
        })}
      </ol>
    </section>
  )
}

export function BookingContextCard({ bookingRef }: { bookingRef: string }) {
  const scope = useScope()
  const { data, error, isPending } = useQuery({
    queryKey: ['travel', ...scope, 'booking', bookingRef],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/travel/bookings/{booking_ref}', {
      params: { path: { booking_ref: bookingRef } }, signal,
    })).data,
  })
  return (
    <Card>
      <CardHeader>
        <CardTitle>Booking</CardTitle>
        {data && <StayStatus booking={data} />}
      </CardHeader>
      {isPending ? <CardContent><Skeleton className="h-40" /></CardContent> :
        error || !data ? <CardContent role="alert">{error?.message ?? 'Booking unavailable.'}</CardContent> :
      <CardContent className="@container">
       {/* Two columns when the card is wide (under a ticket's tabs): the stay on the left, its terms on the right. */}
       <div className="grid gap-4 @2xl:grid-cols-2 @2xl:gap-x-8">
        <div className="min-w-0 space-y-4">
        <p className="font-mono text-xs text-muted">{data.booking_ref}</p>
        <BookingAlert bookingRef={data.booking_ref} />
        {data.items.map(item => (
          <div key={item.id} className="space-y-1">
            <div className="flex flex-wrap justify-between gap-2">
              <h3 className="text-xl font-semibold">{item.hotel?.name ?? item.flight?.number ?? item.type}</h3>
              <MoneyText value={item.price} className="font-medium" />
            </div>
            {item.hotel && <>
              <p className="text-muted">{item.hotel.city}, {item.hotel.country} · {item.hotel.room_type} · {item.hotel.board}</p>
              <p className="flex items-center gap-2"><CalendarDays aria-hidden className="size-4 text-muted" />
                {dateLabel(item.check_in)} – {dateLabel(item.check_out)} · {item.hotel.nights} nights
              </p>
            </>}
          </div>
        ))}
        <p className="flex items-center gap-2"><Users aria-hidden className="size-4 text-muted" />
          {data.travellers.map(person => person.full_name).join(', ')}
        </p>
        <p className="flex justify-between border-t border-line pt-3">
          Amount paid <MoneyText className="font-semibold" value={data.paid} />
        </p>
        {data.open_operations?.map(operation => (
          <div key={operation.id} className="space-y-1 rounded-md bg-sunken p-3 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <strong>{labelFor(operation.type)}</strong>
              <Badge tone="warning">{labelFor(operation.state)}</Badge>
            </div>
            <p>Quoted charge <MoneyText value={operation.charge} /></p>
            <p className="font-mono text-xs text-muted">{operation.external_ref ?? operation.id}</p>
          </div>
        ))}
        </div>
        <div className="min-w-0 space-y-4">
        {data.policy && data.status === 'confirmed' && <PolicyDetails policy={data.policy} />}
        {data.status === 'confirmed' && data.items.length === 1 && data.items[0]?.hotel &&
          <StayOptions key={`stay-${data.booking_ref}`} bookingRef={data.booking_ref} />}
        <PolicyLookup key={`policy-${data.booking_ref}`} />
        </div>
       </div>
      </CardContent>}
    </Card>
  )
}

export function Bookings() {
  const scope = useScope()
  const [q, setQuery] = useState('')
  const [cursors, setCursors] = useState<string[]>([])
  const cursor = cursors.at(-1)
  const { data, error, isPending } = useQuery({
    queryKey: ['travel', ...scope, 'bookings', q, cursor],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/travel/bookings', {
      params: { query: { q, cursor, limit: 20 } }, signal,
    })).data,
  })
  return (
    <div className="max-w-[75rem] space-y-5">
      <h1 className="text-xl font-[650] tracking-tight sm:text-2xl">Bookings</h1>
      <form className="flex gap-2" role="search" onSubmit={event => {
        event.preventDefault()
        setCursors([])
        setQuery(String(new FormData(event.currentTarget).get('query') ?? '').trim())
      }}>
        <Input name="query" type="search" aria-label="Search bookings" placeholder="Booking reference, traveller or city" />
        <Button type="submit"><Search aria-hidden />Search</Button>
      </form>
      {isPending ? <Skeleton className="h-40" /> : error ? <p role="alert">{error.message}</p> :
        !data?.items.length ? <EmptyState title="No matching bookings">Try another traveller, reference or city.</EmptyState> :
        <ul className="space-y-3">
          {data.items.map(booking => {
            const item = booking.items[0]
            return <li key={booking.id}>
              <Link className="flex items-center gap-3 rounded-lg border border-line bg-surface p-4 hover:border-accent"
                to={'/agency/bookings/' + encodeURIComponent(booking.booking_ref)}>
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                    {booking.booking_ref}<StayStatus booking={booking} />
                  </div>
                  <p className="font-semibold">{item?.hotel?.name ?? booking.lead_traveller}</p>
                  <p className="text-sm text-muted">{booking.lead_traveller} · {item?.hotel?.city} · {dateLabel(item?.check_in)}</p>
                </div>
                <MoneyText value={booking.total} className="text-sm font-medium" />
                <ChevronRight className="size-4 text-muted" aria-hidden />
              </Link>
            </li>
          })}
        </ul>}
      {Boolean(cursor || data?.next_cursor) && <div className="flex justify-between">
        <Button variant="secondary" disabled={!cursor} onClick={() => setCursors(cursors.slice(0,-1))}>Previous</Button>
        <Button disabled={!data?.next_cursor} onClick={() => {
          if (data?.next_cursor) setCursors([...cursors, data.next_cursor])
        }}>Next</Button>
      </div>}
    </div>
  )
}

export function BookingPage() {
  const { bookingRef } = useParams()
  return (
    <div className="max-w-[47.5rem] space-y-4">
      <PageHeader back={{ to: '/agency/bookings', label: 'Bookings' }} title="Booking details"
        meta={bookingRef && <EntityRef>{bookingRef}</EntityRef>} className="mb-2" />
      {bookingRef && <BookingContextCard bookingRef={bookingRef} />}
    </div>
  )
}
