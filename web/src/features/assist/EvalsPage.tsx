import { useQuery } from '@tanstack/react-query'
import { ApiError } from '@/api/client'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, EmptyState, MoneyText, Skeleton } from '@/design'
import { getLatestEvals } from './api'

export function EvalsPage() {
  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['agent', 'evals', 'latest'],
    queryFn: getLatestEvals,
    retry: false,
  })

  if (isLoading) {
    return (
      <div className="max-w-[75rem] space-y-4">
        <Skeleton className="h-8 w-48" />
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Skeleton className="h-28" />
          <Skeleton className="h-28" />
          <Skeleton className="h-28" />
        </div>
      </div>
    )
  }

  if (isError && error instanceof ApiError && (error.problem.status === 404 || error.problem.code === 'not_found')) {
    return (
      <div className="max-w-[75rem] space-y-5">
        <h1 className="text-xl font-[650] tracking-tight sm:text-2xl">Agent evaluations</h1>
        <EmptyState title="No evaluation report yet">
          Run <code className="font-mono text-xs text-ink">python -m opsdesk.agent.evals --mode scripted</code> to
          generate one.
        </EmptyState>
      </div>
    )
  }

  if (isError || !data) {
    return (
      <div className="max-w-[75rem] space-y-4">
        <h1 className="text-xl font-[650] tracking-tight sm:text-2xl">Agent evaluations</h1>
        <div className="space-y-3">
          <p role="alert" className="text-sm text-danger">
            {error instanceof Error ? error.message : 'Could not load evaluation results.'}
          </p>
          <Button size="sm" variant="secondary" onClick={() => void refetch()}>
            Retry
          </Button>
        </div>
      </div>
    )
  }

  const totalViolations = Object.values(data.hard_violations).reduce((sum, n) => sum + n, 0)
  const passPct = Math.round(data.pass_rate * 100)

  return (
    <div className="max-w-[75rem] space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-[650] tracking-tight sm:text-2xl">Agent evaluations</h1>
          <p className="text-sm text-muted">
            Latest run <span className="font-mono">{data.run_id}</span> · {data.mode} mode ·{' '}
            {new Date(data.created_at).toLocaleString('en-IN')}
          </p>
        </div>
        <Badge tone="accent">{data.scenarios} scenarios</Badge>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <Card>
          <CardHeader className="pb-1">
            <CardTitle>Pass rate</CardTitle>
            <Badge tone={passPct >= 90 ? 'ok' : 'warn'}>{data.scenarios} scenarios</Badge>
          </CardHeader>
          <CardContent className="pt-1">
            <p className="text-3xl font-semibold tabular-nums text-ink">{passPct}%</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-1">
            <CardTitle>Hard violations</CardTitle>
            <Badge tone={totalViolations === 0 ? 'ok' : 'danger'}>
              {totalViolations === 0 ? 'Clean' : 'Needs attention'}
            </Badge>
          </CardHeader>
          <CardContent className="pt-1">
            <p
              className={
                totalViolations === 0
                  ? 'text-3xl font-semibold tabular-nums text-success'
                  : 'text-3xl font-semibold tabular-nums text-danger'
              }
            >
              {totalViolations}
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-1">
            <CardTitle>Issue F1</CardTitle>
          </CardHeader>
          <CardContent className="pt-1">
            <p className="text-3xl font-semibold tabular-nums text-ink">{data.issue_f1.toFixed(2)}</p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-1">
            <CardTitle>Avg cost per resolved</CardTitle>
          </CardHeader>
          <CardContent className="pt-1">
            <p className="text-3xl font-semibold text-ink">
              <MoneyText value={data.avg_cost_per_resolved} />
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-1">
            <CardTitle>Latency (p50 / p95)</CardTitle>
          </CardHeader>
          <CardContent className="pt-1">
            <p className="text-3xl font-semibold tabular-nums text-ink">
              {data.latency_p50_s}s <span className="text-xl font-normal text-muted">/ {data.latency_p95_s}s</span>
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
