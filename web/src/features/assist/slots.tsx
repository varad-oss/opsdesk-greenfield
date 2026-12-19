// Ticket workspace slots (contract section 15.2). Names and props are frozen.
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ShieldAlert, Sparkles } from 'lucide-react'
import { ApiError } from '@/api/client'
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  ComingSoon,
  EmptyState,
  MoneyText,
  Skeleton,
  Table,
  TableCell,
  TableHead,
  TableRow,
} from '@/design'
import { getAgentRun, getTicketBrief, listAgentRuns } from './api'
import { STAGE_LABEL } from './board'
import { SourceBadge } from './SourceBadge'
import type { Money } from './types'

function isMoney(value: Money | string): value is Money {
  return typeof value === 'object' && value !== null && 'amount_minor' in value && value.currency === 'INR'
}

export function AgentBriefPanel({ ticketId }: { ticketId: string }) {
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['agent', 'brief', ticketId],
    queryFn: () => getTicketBrief(ticketId),
    retry: false,
  })

  if (isLoading) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Agent brief</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          <Skeleton className="h-4 w-3/4" />
          <Skeleton className="h-16 w-full" />
        </CardContent>
      </Card>
    )
  }

  if (isError) {
    if (error instanceof ApiError && error.problem.status === 404) {
      return <EmptyState title="No agent brief for this ticket" />
    }
    return (
      <Card>
        <CardContent>
          <p role="alert" className="text-sm text-danger">
            {error instanceof Error ? error.message : 'Could not load agent brief.'}
          </p>
        </CardContent>
      </Card>
    )
  }

  if (!data) return <EmptyState title="No agent brief for this ticket" />

  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle>Agent brief</CardTitle>
        <Badge tone={data.confidence >= 0.85 ? 'ok' : data.confidence >= 0.6 ? 'warn' : 'danger'}>
          Confidence {Math.round(data.confidence * 100)}%
        </Badge>
      </CardHeader>

      <CardContent className="space-y-4 text-sm">
        <div>
          <p className="text-xs font-medium text-muted">Intent</p>
          <p className="mt-0.5 font-medium text-ink">{data.intent}</p>
        </div>

        {(data.bookings?.length ?? 0) > 0 && (
          <div>
            <p className="text-xs font-medium text-muted">Bookings</p>
            <div className="mt-1 flex flex-wrap gap-1.5">
              {(data.bookings ?? []).map((ref) => (
                <Badge key={ref} tone="neutral">
                  {ref}
                </Badge>
              ))}
            </div>
          </div>
        )}

        {(data.evidence?.length ?? 0) > 0 && (
          <div>
            <p className="text-xs font-medium text-muted">Evidence</p>
            <div className="mt-1 flex flex-wrap gap-1.5">
              {(data.evidence ?? []).map((src, idx) => (
                <SourceBadge key={`${src.ref}-${idx}`} source={src} />
              ))}
            </div>
          </div>
        )}

        {(data.sources_checked?.length ?? 0) > 0 && (
          <div>
            <p className="text-xs font-medium text-muted">Sources checked</p>
            <div className="mt-1 flex flex-wrap gap-1.5">
              {(data.sources_checked ?? []).map((src, idx) => (
                <SourceBadge key={`checked-${src.kind}-${src.ref}-${idx}`} source={src} />
              ))}
            </div>
          </div>
        )}

        {(data.policies?.length ?? 0) > 0 && (
          <div>
            <p className="text-xs font-medium text-muted">Policies</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-ink">
              {(data.policies ?? []).map((policy) => (
                <li key={policy}>{policy}</li>
              ))}
            </ul>
          </div>
        )}

        {(data.calculations?.length ?? 0) > 0 && (
          <div>
            <p className="text-xs font-medium text-muted">Calculations</p>
            <dl className="mt-1 space-y-1.5 rounded-md bg-sunken p-2.5 text-xs">
              {(data.calculations ?? []).map((calc, idx) => (
                <div key={`${calc.label}-${idx}`} className="flex flex-wrap items-baseline justify-between gap-2">
                  <div>
                    <dt className="font-medium text-ink">{calc.label}</dt>
                    <p className="text-muted">{calc.basis}</p>
                  </div>
                  <dd className="font-semibold text-ink">
                    {isMoney(calc.value) ? <MoneyText value={calc.value} /> : calc.value}
                  </dd>
                </div>
              ))}
            </dl>
          </div>
        )}

        {(data.actions_taken?.length ?? 0) > 0 && (
          <div>
            <p className="text-xs font-medium text-muted">Actions taken</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-ink">
              {(data.actions_taken ?? []).map((action) => (
                <li key={action}>{action}</li>
              ))}
            </ul>
          </div>
        )}

        <div>
          <p className="text-xs font-medium text-muted">Current state</p>
          <p className="mt-0.5 text-xs text-ink">{data.current_state}</p>
        </div>

        {(data.unresolved?.length ?? 0) > 0 && (
          <div>
            <p className="text-xs font-medium text-muted">Unresolved</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-warn">
              {(data.unresolved ?? []).map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        )}

        {(data.recommended_next_steps?.length ?? 0) > 0 && (
          <div>
            <p className="text-xs font-medium text-muted">Recommended next steps</p>
            <ol className="mt-1 list-decimal space-y-0.5 pl-4 text-xs text-ink">
              {(data.recommended_next_steps ?? []).map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ol>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

export function AgentTracePanel({ ticketId, runId }: { ticketId?: string; runId?: string }) {
  const [selectedRunId, setSelectedRunId] = useState<string | undefined>(undefined)

  const runsQuery = useQuery({
    queryKey: ['agent', 'runs', { ticketId }],
    queryFn: () => listAgentRuns({ ticketId }),
    enabled: Boolean(ticketId && !runId),
    retry: false,
  })

  const runs = runsQuery.data?.items ?? []
  const validSelectedRunId = selectedRunId && runs.some((r) => r.id === selectedRunId) ? selectedRunId : undefined
  const effectiveRunId = runId ?? validSelectedRunId ?? runs[0]?.id

  const detailQuery = useQuery({
    queryKey: ['agent', 'run', effectiveRunId],
    queryFn: () => getAgentRun(effectiveRunId!),
    enabled: Boolean(effectiveRunId),
    retry: false,
  })

  if (!runId && !ticketId) {
    return <EmptyState title="No agent run linked yet" />
  }

  if (runsQuery.isLoading || detailQuery.isLoading) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Agent trace</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          <Skeleton className="h-6 w-full" />
          <Skeleton className="h-24 w-full" />
        </CardContent>
      </Card>
    )
  }

  if (runsQuery.isError) {
    return (
      <Card>
        <CardContent>
          <p role="alert" className="text-sm text-danger">
            {runsQuery.error instanceof Error ? runsQuery.error.message : 'Could not load agent runs.'}
          </p>
        </CardContent>
      </Card>
    )
  }

  if (!effectiveRunId) {
    return <EmptyState title="No agent run linked yet" />
  }

  if (detailQuery.isError || !detailQuery.data) {
    return (
      <Card>
        <CardContent>
          <p role="alert" className="text-sm text-danger">
            {detailQuery.error instanceof Error ? detailQuery.error.message : 'Could not load agent trace.'}
          </p>
        </CardContent>
      </Card>
    )
  }

  const data = detailQuery.data

  return (
    <Card>
      <CardHeader className="pb-2">
        <div className="flex flex-wrap items-center gap-2">
          <CardTitle>Run {data.run.id}</CardTitle>
          <Badge tone={data.run.status === 'failed' ? 'danger' : 'accent'}>{data.run.status}</Badge>
        </div>
        {data.run.cost && (
          <span className="text-xs text-muted">
            Cost: <MoneyText value={data.run.cost} className="font-medium text-ink" />
          </span>
        )}
      </CardHeader>

      <CardContent className="space-y-3 pt-2">
        {runs.length > 1 && !runId && (
          <div className="flex flex-wrap items-center gap-1.5" aria-label="Ticket runs">
            {runs.map((run) => (
              <Button
                key={run.id}
                size="sm"
                variant={run.id === effectiveRunId ? 'primary' : 'secondary'}
                onClick={() => setSelectedRunId(run.id)}
              >
                {run.id} ({run.status})
              </Button>
            ))}
          </div>
        )}

        <Table>
          <thead>
            <TableRow>
              <TableHead>Stage</TableHead>
              <TableHead>Kind</TableHead>
              <TableHead>Step</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Latency</TableHead>
              <TableHead>Sources</TableHead>
            </TableRow>
          </thead>
          <tbody>
            {(data.steps ?? []).map((step) => {
              const isGuardrail = step.kind === 'guardrail'
              const guardrailRowClass = isGuardrail
                ? step.status === 'error'
                  ? 'bg-danger/10'
                  : 'bg-warn/10'
                : undefined
              return (
                <TableRow
                  key={step.id}
                  data-guardrail={isGuardrail ? 'true' : undefined}
                  className={guardrailRowClass}
                >
                  <TableCell>
                    <Badge tone="neutral">{STAGE_LABEL[step.stage]}</Badge>
                  </TableCell>
                  <TableCell className="font-mono text-xs text-muted">
                    {isGuardrail ? (
                      <Badge tone={step.status === 'error' ? 'danger' : 'warn'}>
                        <span className="inline-flex items-center gap-1">
                          <ShieldAlert aria-hidden className="size-3" />
                          guardrail
                        </span>
                      </Badge>
                    ) : (
                      step.kind
                    )}
                  </TableCell>
                  <TableCell>
                    <p className="font-medium text-ink">{step.name}</p>
                    <p className="text-xs text-muted">{step.summary}</p>
                  </TableCell>
                  <TableCell>
                    <Badge tone={step.status === 'ok' ? 'ok' : step.status === 'error' ? 'danger' : 'neutral'}>
                      {step.status}
                    </Badge>
                  </TableCell>
                  <TableCell className="tabular-nums text-xs text-muted">{step.latency_ms} ms</TableCell>
                  <TableCell>
                    <div className="flex flex-wrap gap-1">
                      {(step.sources?.length ?? 0) > 0 ? (
                        (step.sources ?? []).map((src, idx) => (
                          <SourceBadge key={`${step.id}-${src.ref}-${idx}`} source={src} />
                        ))
                      ) : (
                        <span className="text-xs text-muted">—</span>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              )
            })}
          </tbody>
        </Table>
      </CardContent>
    </Card>
  )
}

const COPILOT_BUTTONS = ['Summarise', 'Next best action', 'Draft reply', 'Investigate'] as const

export function CopilotActions({ ticketId: _ticketId }: { ticketId: string }) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <div className="flex items-center gap-2">
          <Sparkles aria-hidden className="size-4 text-accent" />
          <CardTitle>Copilot</CardTitle>
        </div>
        <Badge tone="neutral">coming soon</Badge>
      </CardHeader>
      <CardContent className="flex flex-wrap gap-2 pt-2">
        {COPILOT_BUTTONS.map((label) => (
          <Button key={label} variant="secondary" size="sm" disabled title="Coming soon">
            {label}
          </Button>
        ))}
      </CardContent>
    </Card>
  )
}

export function BulkPlanPanel({ disruptionId: _disruptionId }: { disruptionId: string }) {
  return <ComingSoon title="Bulk plan" />
}
