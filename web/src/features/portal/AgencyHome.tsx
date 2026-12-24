import { AlertTriangle, ArrowRight, BadgeIndianRupee, CalendarDays, Sparkles } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { Button, EmptyState, MoneyText, PageContainer, PageHeader, Panel, PanelPart, Section, Skeleton } from '@/design'
import {
  type Advisory,
  type Booking,
  bookingsTouchedBy,
  formatDay,
  isOverdue,
  type Refund,
  UNFINISHED,
  useAdvisories,
  useAssistantSessions,
  useBookings,
  useRecentTickets,
  useNow,
  useOpeningMessages,
  useRefunds,
} from './api'

const UPCOMING_DAYS = 30
const SHOWN_CONVERSATIONS = 3
const OPENING_CHARS = 90
const when = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const DAY = 86_400_000

type Need = { key: string; icon: ReactNode; text: ReactNode; to: string; action: string }

/** The agency's day at a glance: what waits on them first, then their tickets, money and stays. */
export function AgencyHome() {
  const sessions = useAssistantSessions()
  const refunds = useRefunds()
  const advisories = useAdvisories()
  const bookings = useBookings()
  const tickets = useRecentTickets()
  const now = useNow()

  const loading = sessions.isPending || refunds.isPending || advisories.isPending || bookings.isPending
  const needsError = sessions.error ?? refunds.error ?? advisories.error ?? bookings.error
  const waiting = (sessions.data ?? [])
    .filter((session) => session.status === 'waiting_user')
    .sort((a, b) => b.created_at.localeCompare(a.created_at))
  const olderWaiting = Math.max(0, waiting.length - SHOWN_CONVERSATIONS)
  const shown = waiting.slice(0, SHOWN_CONVERSATIONS)
  const openings = useOpeningMessages(shown.map((session) => session.id))
  const needs = loading
    ? []
    : [
        ...shown.map<Need>((session, index) => ({
          key: session.id,
          icon: <Sparkles aria-hidden />,
          text: waitingText(session.created_at, openings[index]?.data),
          to: `/agency/assist/${session.id}`,
          action: `Answer the assistant conversation from ${when.format(new Date(session.created_at))}`,
        })),
        ...(refunds.data ?? []).filter((refund) => isOverdue(refund, now)).map<Need>((refund) => overdueNeed(refund)),
        ...(advisories.data ?? []).flatMap((advisory) => alertNeed(advisory, bookings.data ?? [])),
      ]
  const needCount = needs.length + olderWaiting

  return (
    <PageContainer size="wide" className="space-y-8">
      <PageHeader
        title="Home"
        description={
          loading ? 'What needs you today.' : needsError ? 'Some items could not be loaded.' : summary(needCount)
        }
      />

      <Section title="Needs you" id="home-needs">
        {loading ? (
          <Skeleton className="h-28" />
        ) : needsError ? (
          <Panel className="px-4 py-5 text-sm text-danger">
            <p role="alert">Could not load items needing your attention: {needsError.message}</p>
          </Panel>
        ) : needs.length === 0 ? (
          <Panel className="px-4 py-5 text-sm text-muted">Nothing needs you right now.</Panel>
        ) : (
          <Panel>
            <ul>
              {needs.map((need) => (
                <li key={need.key} className="flex items-start gap-3 border-t border-line px-4 py-3 first:border-t-0">
                  <span className="mt-0.5 text-warning [&_svg]:size-4">{need.icon}</span>
                  <p className="min-w-0 flex-1 text-sm text-ink">{need.text}</p>
                  <Link
                    to={need.to}
                    aria-label={need.action}
                    className="inline-flex shrink-0 items-center gap-1 text-sm font-medium text-accent hover:underline"
                  >
                    Open
                    <ArrowRight className="size-3.5" aria-hidden />
                  </Link>
                </li>
              ))}
            </ul>
            {olderWaiting > 0 && (
              <p className="border-t border-line px-4 py-3 text-sm text-muted">
                {olderWaiting} older assistant {olderWaiting === 1 ? 'conversation also waits' : 'conversations also wait'}{' '}
                for your answer.{' '}
                <Link to="/agency/assist" className="font-medium text-accent underline underline-offset-2">
                  See all conversations
                </Link>
              </p>
            )}
          </Panel>
        )}
      </Section>

      <div className="grid gap-8 lg:grid-cols-2">
        <YourTickets data={tickets.data} pending={tickets.isPending} error={tickets.error} />
        <RefundsInProgress refunds={refunds.data} pending={refunds.isPending} error={refunds.error} />
      </div>
      <ComingUp bookings={bookings.data} pending={bookings.isPending} error={bookings.error} now={now} />
    </PageContainer>
  )
}

function waitingText(createdAt: string, opening: string | null | undefined) {
  const started = when.format(new Date(createdAt))
  if (!opening) return `The assistant is waiting for your answer in a conversation from ${started}.`
  return (
    <>
      The assistant is waiting for your answer about “<span className="text-ink">{shorten(opening)}</span>”
      <span className="text-muted"> · {started}</span>
    </>
  )
}

const shorten = (text: string) => (text.length > OPENING_CHARS ? `${text.slice(0, OPENING_CHARS - 1).trimEnd()}…` : text)

function summary(count: number) {
  if (count === 0) return 'Nothing waits on you. Your tickets, refunds and stays are below.'
  return `${count} ${count === 1 ? 'thing needs' : 'things need'} you. The rest of your account is below.`
}

function overdueNeed(refund: Refund): Need {
  return {
    key: refund.id,
    icon: <BadgeIndianRupee aria-hidden />,
    text: (
      <>
        Refund <span className="tabular-nums">{refund.refund_ref}</span> of <MoneyText value={refund.amount} /> is
        overdue: it was expected by {formatDay(refund.expected_by)}.
      </>
    ),
    to: '/agency/refunds',
    action: `See refund ${refund.refund_ref}`,
  }
}

function alertNeed(advisory: Advisory, bookings: Booking[]): Need[] {
  const touched = bookingsTouchedBy(advisory, bookings)
  if (touched.length === 0) return []
  return [
    {
      key: advisory.id,
      icon: <AlertTriangle aria-hidden />,
      text: (
        <>
          {advisory.title} may affect {touched.map((booking) => booking.booking_ref).join(', ')}.
        </>
      ),
      to: '/agency/alerts',
      action: `See the alert: ${advisory.title}`,
    },
  ]
}

function Stat({ value, label }: { value: ReactNode; label: string }) {
  return (
    <div>
      <p className="text-2xl font-semibold text-ink tabular-nums">{value}</p>
      <p className="text-meta text-muted">{label}</p>
    </div>
  )
}

function YourTickets({
  data,
  pending,
  error,
}: {
  data: ReturnType<typeof useRecentTickets>['data']
  pending: boolean
  error: Error | null
}) {
  const items = data?.items ?? []
  const unfinished = items.filter((ticket) => UNFINISHED.includes(ticket.status))
  const waitingOnYou = items.filter((ticket) => ticket.status === 'pending')
  const more = data?.more ? '+' : ''
  return (
    <Section
      title="Your tickets"
      id="home-tickets"
      action={
        <Link to="/agency/tickets" className="text-accent hover:underline">
          All tickets
        </Link>
      }
    >
      {pending ? (
        <Skeleton className="h-24" />
      ) : error ? (
        <Panel className="px-4 py-4 text-sm text-danger">
          <p role="alert">Could not load tickets: {error.message}</p>
        </Panel>
      ) : (
        <Panel className="grid grid-cols-2 gap-4 px-4 py-4">
          <Stat value={`${unfinished.length}${more}`} label="Open with the operations team" />
          <Stat value={waitingOnYou.length} label="Waiting for your reply" />
        </Panel>
      )}
    </Section>
  )
}

function RefundsInProgress({ refunds, pending, error }: { refunds?: Refund[]; pending: boolean; error: Error | null }) {
  const moving = (refunds ?? []).filter((refund) => refund.status !== 'completed' && refund.status !== 'failed')
  const total = moving.reduce((sum, refund) => sum + refund.amount.amount_minor, 0)
  return (
    <Section
      title="Refunds in progress"
      id="home-refunds"
      action={
        <Link to="/agency/refunds" className="text-accent hover:underline">
          All refunds
        </Link>
      }
    >
      {pending ? (
        <Skeleton className="h-24" />
      ) : error ? (
        <Panel className="px-4 py-4 text-sm text-danger">
          <p role="alert">Could not load refunds: {error.message}</p>
        </Panel>
      ) : (
        <Panel className="grid grid-cols-2 gap-4 px-4 py-4">
          <Stat value={moving.length} label={moving.length === 1 ? 'Refund on its way' : 'Refunds on their way'} />
          <Stat value={<MoneyText value={{ amount_minor: total, currency: 'INR' }} />} label="Still to arrive" />
        </Panel>
      )}
    </Section>
  )
}

function ComingUp({
  bookings,
  pending,
  error,
  now,
}: {
  bookings?: Booking[]
  pending: boolean
  error: Error | null
  now: number
}) {
  const stays = (bookings ?? [])
    .flatMap((booking) =>
      booking.items
        .filter((item) => item.hotel && item.check_in && item.status !== 'cancelled')
        .map((item) => ({ booking, item, at: new Date(item.check_in as string).getTime() })),
    )
    .filter(({ at }) => at >= now - DAY && at <= now + UPCOMING_DAYS * DAY)
    .sort((a, b) => a.at - b.at)

  return (
    <Section
      title="Coming up"
      description={`Check-ins in the next ${UPCOMING_DAYS} days.`}
      id="home-coming-up"
      action={
        <Link to="/agency/bookings" className="text-accent hover:underline">
          All bookings
        </Link>
      }
    >
      {pending ? (
        <Skeleton className="h-24" />
      ) : error ? (
        <Panel className="px-4 py-4 text-sm text-danger">
          <p role="alert">Could not load upcoming stays: {error.message}</p>
        </Panel>
      ) : stays.length === 0 ? (
        <EmptyState title="No check-ins soon" size="compact" icon={CalendarDays}>
          Stays starting in the next {UPCOMING_DAYS} days appear here.
        </EmptyState>
      ) : (
        <Panel>
          {stays.map(({ booking, item }) => (
            <PanelPart key={item.id}>
              <Link
                to={`/agency/bookings/${encodeURIComponent(booking.booking_ref)}`}
                className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 hover:text-accent"
              >
                <span className="font-medium">
                  {item.hotel?.name}, {item.hotel?.city}
                </span>
                <span className="text-sm text-muted tabular-nums">
                  {booking.lead_traveller} · {booking.booking_ref} · {formatDay(item.check_in)}
                </span>
              </Link>
            </PanelPart>
          ))}
        </Panel>
      )}
      {!pending && stays.length > 0 && (
        <Button asChild variant="secondary" size="sm">
          <Link to="/agency/assist">Ask the assistant about a stay</Link>
        </Button>
      )}
    </Section>
  )
}
