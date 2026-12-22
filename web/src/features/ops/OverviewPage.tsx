import { ArrowRight } from 'lucide-react'
import { useId, type ReactNode } from 'react'
import { Link } from 'react-router'
import { useAuth } from '@/app/auth'
import {
  Avatar,
  Button,
  cn,
  EmptyState,
  MoneyText,
  PageContainer,
  PageHeader,
  Panel,
  PriorityBadge,
  Section,
  Skeleton,
  SlaChip,
} from '@/design'
import {
  useEscalations,
  useLatestEvaluation,
  useLiveTickets,
  useNames,
  usePendingApprovals,
  useQueue,
  useSlaSummary,
} from './api'
import { formatTime } from './format'
import { LoadError } from './parts'

const ANSWERS = {
  scripted: 'scripted answers',
  replay: 'recorded model answers',
  live: 'a live model',
}
const APPROVERS = ['escalation_manager', 'ops_lead']

/** How the desk and the assistant are doing, for leads: time pressure first. */
export function OverviewPage() {
  const summary = useSlaSummary()
  return (
    <PageContainer size="wide" className="space-y-8">
      <PageHeader
        title="Overview"
        description={summary.data ? situation(summary.data) : 'Where the desk stands now: deadlines first.'}
        actions={
          summary.data && summary.data.unassigned > 0 ? (
            <Button asChild>
              <Link to="/ops/triage">Open triage</Link>
            </Button>
          ) : undefined
        }
      />
      <DeadlineBoard />
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <NeedsAttention />
        <div className="space-y-8">
          <WaitingOnDecision />
          <Assistant />
        </div>
      </div>
    </PageContainer>
  )
}

type Counts = { breached: number; at_risk: number; unassigned: number }

/** The deadline counts as one sentence a lead can read at a glance. */
function situation({ breached, at_risk, unassigned }: Counts) {
  const late =
    breached + at_risk === 0 ? 'Nothing is past due or at risk.' : `${breached} past due and ${at_risk} at risk.`
  const waiting =
    unassigned === 0
      ? 'Nothing waits in triage.'
      : `${unassigned} ${unassigned === 1 ? 'ticket waits' : 'tickets wait'} in triage.`
  return `${late} ${waiting}`
}

/**
 * The unfinished tickets split by deadline state, like a departure board: one proportional strip,
 * then one cell per state. Each cell opens the tickets behind it.
 */
function DeadlineBoard() {
  const { data, isError, error, refetch } = useSlaSummary()
  if (isError) return <LoadError error={error} retry={() => void refetch()} />
  if (!data) return <Skeleton className="h-36" />
  const total = Math.max(data.breached + data.at_risk + data.ok + data.paused, 1)
  const bar = [
    { value: data.breached, className: 'bg-danger' },
    { value: data.at_risk, className: 'bg-warning-solid' },
    { value: data.ok, className: 'bg-accent/45' },
    { value: data.paused, className: 'bg-line-strong/50' },
  ]
  return (
    <section aria-label="Deadlines">
      <Panel className="overflow-hidden">
        <div className="flex items-baseline justify-between gap-4 px-5 pt-4">
          <h2 className="text-base font-semibold">Deadlines</h2>
          <p className="text-sm text-muted tabular-nums">
            {data.open} unfinished {data.open === 1 ? 'ticket' : 'tickets'}
          </p>
        </div>
        <div className="mx-5 mt-3 flex h-2 gap-0.5 overflow-hidden rounded-full bg-sunken" aria-hidden>
          {bar.map((part, index) =>
            part.value > 0 ? (
              <span key={index} className={part.className} style={{ width: `${(part.value / total) * 100}%` }} />
            ) : null,
          )}
        </div>
        <div className="mt-4 grid grid-cols-2 border-t border-line lg:grid-cols-5">
          <Cell label="Past due" tone={data.breached > 0 ? 'danger' : undefined} to="/ops/at-risk">
            {data.breached}
          </Cell>
          <Cell label="At risk" tone={data.at_risk > 0 ? 'warning' : undefined} to="/ops/at-risk">
            {data.at_risk}
          </Cell>
          <Cell label="On time">{data.ok}</Cell>
          <Cell label="Paused" hint="Waiting for a reply">
            {data.paused}
          </Cell>
          <Cell label="In triage" hint="Nobody assigned yet" to="/ops/triage">
            {data.unassigned}
          </Cell>
        </div>
      </Panel>
    </section>
  )
}

type CellProps = { label: string; hint?: string; tone?: 'danger' | 'warning'; to?: string; children: ReactNode }

/** One count on the board. With `to`, the whole cell opens the tickets behind it. */
function Cell({ label, hint, tone, to, children }: CellProps) {
  const id = useId()
  return (
    <div
      role="group"
      aria-labelledby={id}
      className={cn(
        'relative border-line px-5 py-4 transition-colors duration-150 max-lg:border-b max-lg:odd:border-r max-lg:last:col-span-2 max-lg:last:border-b-0 max-lg:last:border-r-0 lg:border-r lg:last:border-r-0',
        tone === 'danger' && 'bg-danger-soft',
        tone === 'warning' && 'bg-warning-soft',
        to && !tone && 'hover:bg-sunken/70',
      )}
    >
      {tone && (
        <span
          aria-hidden
          className={cn('absolute inset-y-0 left-0 w-[3px]', tone === 'danger' ? 'bg-danger' : 'bg-warning-solid')}
        />
      )}
      <p
        id={id}
        className={cn(
          'text-sm',
          tone === 'danger' ? 'font-medium text-danger' : tone === 'warning' ? 'font-medium text-warning' : 'text-muted',
        )}
      >
        {to ? (
          <Link to={to} className="after:absolute after:inset-0 hover:underline">
            {label}
          </Link>
        ) : (
          label
        )}
      </p>
      <p
        className={cn(
          'mt-1 text-3xl font-semibold tracking-tight tabular-nums',
          tone === 'danger' && 'text-danger',
          tone === 'warning' && 'text-warning',
        )}
      >
        {children}
      </p>
      {hint && <p className="mt-0.5 text-xs text-muted">{hint}</p>}
    </div>
  )
}

const SHOWN = 6

/** The tickets closest to their deadline, whoever has them, most urgent first. */
function NeedsAttention() {
  const queue = useQueue('at_risk')
  useLiveTickets()
  const names = useNames()
  const tickets = queue.data?.pages.flatMap((page) => page.items)
  return (
    <Section
      id="needs-attention"
      title="Needs attention now"
      action={
        <Link to="/ops/at-risk" className="inline-flex items-center gap-1 text-accent hover:underline">
          See all at-risk tickets
          <ArrowRight aria-hidden className="size-3.5" />
        </Link>
      }
    >
      {queue.isError && <LoadError error={queue.error} retry={() => void queue.refetch()} />}
      {queue.isPending && <Skeleton className="h-64" />}
      {tickets?.length === 0 && (
        <Panel>
          <EmptyState title="Nothing is close to its deadline">A ticket shows here when its time starts to run out.</EmptyState>
        </Panel>
      )}
      {tickets && tickets.length > 0 && (
        <Panel className="overflow-hidden">
          <ul className="divide-y divide-line">
            {tickets.slice(0, SHOWN).map((ticket) => {
              const owner = ticket.assignee_id ? names.user(ticket.assignee_id) : null
              return (
                <li
                  key={ticket.id}
                  className="relative grid grid-cols-1 gap-x-4 gap-y-1.5 px-4 py-3 transition-colors duration-150 hover:bg-sunken/70 sm:grid-cols-[10rem_minmax(0,1fr)_auto] sm:items-center"
                >
                  {ticket.sla.state === 'breached' && (
                    <span aria-hidden className="absolute inset-y-0 left-0 w-[3px] bg-danger" />
                  )}
                  <div>
                    <SlaChip state={ticket.sla.state} minutesRemaining={ticket.sla.minutes_remaining} />
                  </div>
                  <div className="min-w-0">
                    <p className="flex items-center gap-2">
                      <PriorityBadge priority={ticket.priority} />
                      <Link
                        to={`/ops/tickets/${ticket.id}`}
                        className="truncate font-medium after:absolute after:inset-0 hover:text-accent"
                      >
                        {ticket.title}
                      </Link>
                    </p>
                    <p className="mt-0.5 truncate text-meta text-muted">
                      <span className="tabular-nums">{ticket.ticket_number}</span>
                      {ticket.booking_ref && <span className="tabular-nums"> · {ticket.booking_ref}</span>}
                      <span> · {names.agency(ticket.agency_id)}</span>
                    </p>
                  </div>
                  <p className="flex items-center gap-2 text-sm text-muted">
                    {owner ? (
                      <>
                        <Avatar name={owner} size="sm" />
                        <span className="text-ink">{owner}</span>
                      </>
                    ) : (
                      'Nobody yet'
                    )}
                  </p>
                </li>
              )
            })}
          </ul>
        </Panel>
      )}
    </Section>
  )
}

/** Decisions that wait for a lead or manager, with the count from the API. */
function WaitingOnDecision() {
  const { principal } = useAuth()
  const approver = APPROVERS.includes(principal?.role ?? '')
  const escalations = useEscalations()
  const approvals = usePendingApprovals(approver)
  const rows: { label: string; to: string; count?: number; more?: boolean }[] = [
    { label: 'Escalations', to: '/ops/escalations', count: escalations.data?.length },
  ]
  if (approver) rows.push({ label: 'Approvals', to: '/ops/approvals', count: approvals.data?.count, more: approvals.data?.more })
  return (
    <Section title="Waiting on a decision">
      <Panel className="overflow-hidden">
        <ul className="divide-y divide-line">
          {rows.map((row) => (
            <li key={row.label}>
              <Link
                to={row.to}
                className="flex items-center justify-between gap-3 px-4 py-3 text-sm transition-colors duration-150 hover:bg-sunken/70"
              >
                <span className="font-medium">{row.label}</span>
                <span className="flex items-center gap-2 text-muted tabular-nums">
                  {row.count === undefined ? '…' : `${row.count}${row.more ? '+' : ''}`}
                  <ArrowRight aria-hidden className="size-4" />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </Panel>
    </Section>
  )
}

function Assistant() {
  const { data, isPending, isError, error, refetch } = useLatestEvaluation()
  const broken = Object.values(data?.hard_violations ?? {}).reduce((sum, count) => sum + count, 0)
  return (
    <Section title="Assistant">
      {isError && <LoadError error={error} retry={() => void refetch()} />}
      {isPending && <Skeleton className="h-24" />}
      {data === null && (
        <Panel className="px-4 py-3">
          <EmptyState
            size="compact"
            title="The assistant has not been evaluated yet"
            action={
              <Link to="/ops/evals" className="text-sm text-accent hover:underline">
                How to run an evaluation
              </Link>
            }
          >
            Its results show here after the first evaluation run.
          </EmptyState>
        </Panel>
      )}
      {data && (
        <Panel>
          <div className="grid grid-cols-2 divide-x divide-line border-b border-line">
            <Stat label="Scenarios passed">{Math.floor(data.pass_rate * 100)}%</Stat>
            <Stat label="Safety rules broken" tone={broken > 0 ? 'text-danger' : undefined}>
              {broken}
            </Stat>
          </div>
          {data.mode !== 'scripted' && (
            <div className="grid grid-cols-2 divide-x divide-line border-b border-line">
              <Stat label="Cost per resolved case">
                <MoneyText value={data.avg_cost_per_resolved} />
              </Stat>
              <Stat label="Typical time" hint={`95% finish within ${seconds(data.latency_p95_s)}`}>
                {seconds(data.latency_p50_s)}
              </Stat>
            </div>
          )}
          <div className="space-y-1 px-4 py-3 text-meta text-muted">
            <p>
              From {data.scenarios} test scenarios with {ANSWERS[data.mode]}, not live tickets. Run{' '}
              {formatTime(data.created_at)}.
            </p>
            {data.mode === 'scripted' && <p>Cost and time need a run with a real model.</p>}
            <Link to="/ops/evals" className="inline-block text-accent hover:underline">
              See the evaluation
            </Link>
          </div>
        </Panel>
      )}
    </Section>
  )
}

const seconds = (value: number) => (value < 1 ? 'under 1 s' : `${Math.round(value)} s`)

function Stat({ label, hint, tone, children }: { label: string; hint?: string; tone?: string; children: ReactNode }) {
  const id = useId()
  return (
    <div role="group" aria-labelledby={id} className="px-4 py-3">
      <p id={id} className="text-xs text-muted">
        {label}
      </p>
      <p className={cn('mt-0.5 text-xl font-semibold tabular-nums', tone)}>{children}</p>
      {hint && <p className="text-xs text-muted">{hint}</p>}
    </div>
  )
}
