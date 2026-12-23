import { CheckCheck, ChevronRight, Inbox } from 'lucide-react'
import { Link } from 'react-router'
import { Badge, EmptyState, labelFor, PageContainer, PageHeader, Panel, Section, Skeleton } from '@/design'
import { type Thread, today, useNow, useSupplierStays, useSupplierThreads } from './api'
import { StayList } from './StaysPage'

const WEEK_DAYS = 7

const time = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const waiting = (thread: Thread) => thread.status === 'awaiting_reply' || thread.status === 'open'
const done = (thread: Thread) => thread.status === 'answered' || thread.status === 'closed'

function ThreadList({ threads, label }: { threads: Thread[]; label: string }) {
  return (
    <Panel>
      <ul aria-label={label}>
        {threads.map((thread) => (
          <li key={thread.id} className="border-t border-line first:border-t-0">
            <Link to={`/supplier/threads/${thread.id}`} className="flex items-center gap-3 px-4 py-3 hover:bg-sunken">
              <div className="min-w-0 flex-1">
                <p className="font-medium text-ink">{thread.subject}</p>
                <p className="text-xs text-muted">
                  {labelFor(thread.status)} · last message {time.format(new Date(thread.last_message_at ?? thread.created_at))}
                </p>
              </div>
              <ChevronRight className="size-4 text-muted" aria-hidden />
            </Link>
          </li>
        ))}
      </ul>
    </Panel>
  )
}

function Count({ value, label }: { value: number; label: string }) {
  return (
    <div className="px-4 py-4">
      <p className="text-2xl font-semibold text-ink tabular-nums">{value}</p>
      <p className="text-meta text-muted">{label}</p>
    </div>
  )
}

/** A supplier's start page: what the operations team is waiting on, then the totals. */
export function SupplierOverview() {
  const threads = useSupplierThreads()
  const stays = useSupplierStays()
  const now = useNow()
  const from = today(now)
  const until = today(now + WEEK_DAYS * 86_400_000)
  const arrivals = (stays.data ?? []).filter(
    (stay) => stay.status !== 'cancelled' && stay.check_in >= from && stay.check_in <= until,
  )
  const all = threads.data ?? []
  const open = all.filter(waiting)
  const answered = all.filter(done)
  return (
    <PageContainer size="wide" className="space-y-8">
      <PageHeader
        title="Overview"
        description={
          threads.data
            ? open.length === 0
              ? 'Nothing waits on you. The operations team will write here when they need a room, a waiver or a refund.'
              : `${open.length} ${open.length === 1 ? 'request waits' : 'requests wait'} for your reply.`
            : 'Requests from the TBO operations team.'
        }
      />
      {threads.isError ? (
        <p role="alert">{threads.error.message}</p>
      ) : threads.isPending ? (
        <Skeleton className="h-40" />
      ) : (
        <>
          <Panel className="grid grid-cols-1 divide-y divide-line sm:grid-cols-3 sm:divide-x sm:divide-y-0">
            <Count value={open.length} label="Waiting for your reply" />
            <Count value={answered.length} label="Answered" />
            <Count value={all.length} label="All conversations" />
          </Panel>
          <Section
            title="Waiting for your reply"
            id="supplier-waiting"
            action={
              <Link to="/supplier/inbox" className="text-accent hover:underline">
                Open the inbox
              </Link>
            }
          >
            {open.length === 0 ? (
              <EmptyState title="You are up to date" size="compact" icon={CheckCheck}>
                New requests appear here and in your inbox.
              </EmptyState>
            ) : (
              <ThreadList threads={open} label="Waiting for your reply" />
            )}
          </Section>
        </>
      )}
      <Section
        title={`Arriving in the next ${WEEK_DAYS} days`}
        id="supplier-arrivals"
        action={
          <Link to="/supplier/stays" className="text-accent hover:underline">
            All stays
          </Link>
        }
      >
        {stays.isPending ? (
          <Skeleton className="h-20" />
        ) : stays.isError ? (
          <p role="alert" className="text-sm text-danger">
            Could not load arrivals: {stays.error.message}
          </p>
        ) : arrivals.length === 0 ? (
          <p className="text-sm text-muted">No arrivals in the next {WEEK_DAYS} days.</p>
        ) : (
          <StayList stays={arrivals} label={`Arriving in the next ${WEEK_DAYS} days`} />
        )}
      </Section>
    </PageContainer>
  )
}

/** Conversations the supplier has already answered or that were closed: the record of what was agreed. */
export function SupplierAnswered() {
  const threads = useSupplierThreads()
  const answered = (threads.data ?? []).filter(done)
  return (
    <PageContainer size="wide" className="space-y-5">
      <PageHeader title="Answered" description="Requests you have replied to, and closed conversations, newest first." />
      {threads.isError ? (
        <p role="alert">{threads.error.message}</p>
      ) : threads.isPending ? (
        <Skeleton className="h-40" />
      ) : answered.length === 0 ? (
        <EmptyState title="Nothing answered yet" icon={Inbox}>
          Once you reply to a request, it moves here.
        </EmptyState>
      ) : (
        <>
          <Badge tone="neutral">{answered.length} conversations</Badge>
          <ThreadList
            threads={[...answered].sort((a, b) =>
              (b.last_message_at ?? b.created_at).localeCompare(a.last_message_at ?? a.created_at),
            )}
            label="Answered conversations"
          />
        </>
      )}
    </PageContainer>
  )
}
