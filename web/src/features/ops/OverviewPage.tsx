import { useId, type ReactNode } from 'react'
import { Link } from 'react-router'
import { Card, cn, EmptyState, MoneyText, Skeleton } from '@/design'
import { useLatestEvaluation, useSlaSummary } from './api'
import { formatTime } from './format'
import { LoadError } from './parts'

const ANSWERS = {
  scripted: 'scripted answers',
  replay: 'recorded model answers',
  live: 'a live model',
}
const GRID = 'grid grid-cols-2 gap-3 lg:grid-cols-5'

/** How the desk and the assistant are doing, for leads. */
export function OverviewPage() {
  return (
    <div className="space-y-8">
      <h1 className="text-xl font-semibold">Overview</h1>
      <Deadlines />
      <Assistant />
    </div>
  )
}

function Deadlines() {
  const { data, isError, error, refetch } = useSlaSummary()
  return (
    <section aria-label="Deadlines" className="space-y-3">
      <div>
        <h2 className="font-semibold">Deadlines</h2>
        {data && (
          <p className="text-sm text-muted">
            {data.open} unfinished {data.open === 1 ? 'ticket' : 'tickets'}
          </p>
        )}
      </div>
      {isError && <LoadError error={error} retry={() => void refetch()} />}
      {!data && !isError && <Skeleton className="h-24" />}
      {data && (
        <div className={GRID}>
          <Tile label="Past due" tone={data.breached > 0 ? 'text-danger' : undefined} to="/ops/at-risk">
            {data.breached}
          </Tile>
          <Tile label="At risk" tone={data.at_risk > 0 ? 'text-warn' : undefined} to="/ops/at-risk">
            {data.at_risk}
          </Tile>
          <Tile label="On time">{data.ok}</Tile>
          <Tile label="Paused" hint="Waiting for a reply">
            {data.paused}
          </Tile>
          <Tile label="In triage" hint="Nobody assigned yet" to="/ops/triage">
            {data.unassigned}
          </Tile>
        </div>
      )}
    </section>
  )
}

function Assistant() {
  const { data, isPending, isError, error, refetch } = useLatestEvaluation()
  const broken = Object.values(data?.hard_violations ?? {}).reduce((sum, count) => sum + count, 0)
  return (
    <section aria-label="Assistant" className="space-y-3">
      <div>
        <h2 className="font-semibold">Assistant</h2>
        {data && (
          <p className="text-sm text-muted">
            From {data.scenarios} test scenarios with {ANSWERS[data.mode]}, not live tickets. Run{' '}
            {formatTime(data.created_at)}.{' '}
            <Link to="/ops/evals" className="text-accent hover:underline">
              See the evaluation
            </Link>
          </p>
        )}
      </div>
      {isError && <LoadError error={error} retry={() => void refetch()} />}
      {isPending && <Skeleton className="h-24" />}
      {data === null && (
        <EmptyState title="The assistant has not been evaluated yet">
          Its results show here after the first evaluation run.
        </EmptyState>
      )}
      {data && (
        <div className={GRID}>
          <Tile label="Scenarios passed">{Math.floor(data.pass_rate * 100)}%</Tile>
          <Tile label="Safety rules broken" tone={broken > 0 ? 'text-danger' : undefined}>
            {broken}
          </Tile>
          {data.mode !== 'scripted' && (
            <>
              <Tile label="Cost per resolved case">
                <MoneyText value={data.avg_cost_per_resolved} />
              </Tile>
              <Tile label="Typical time" hint={`95% finish within ${seconds(data.latency_p95_s)}`}>
                {seconds(data.latency_p50_s)}
              </Tile>
            </>
          )}
        </div>
      )}
      {data?.mode === 'scripted' && (
        <p className="text-sm text-muted">Cost and time need a run with a real model.</p>
      )}
    </section>
  )
}

const seconds = (value: number) => (value < 1 ? 'under 1 s' : `${Math.round(value)} s`)

type TileProps = {
  label: string
  hint?: string
  tone?: string
  to?: string
  children: ReactNode
}

/** One number. With `to`, the whole tile opens the tickets behind it. */
function Tile({ label, hint, tone, to, children }: TileProps) {
  const id = useId()
  return (
    <Card role="group" aria-labelledby={id} className={cn('relative p-4', to && 'hover:border-accent')}>
      <p id={id} className="text-sm text-muted">
        {to ? (
          <Link to={to} className="after:absolute after:inset-0">
            {label}
          </Link>
        ) : (
          label
        )}
      </p>
      <p className={cn('text-2xl font-semibold tabular-nums', tone)}>{children}</p>
      {hint && <p className="text-xs text-muted">{hint}</p>}
    </Card>
  )
}
