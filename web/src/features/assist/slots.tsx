// Ticket workspace slots (contract section 15.2). Names and props are frozen.
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Copy, Loader2, ShieldAlert, Sparkles } from 'lucide-react'
import { ApiError } from '@/api/client'
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  EmptyState,
  MoneyText,
  Skeleton,
  Table,
  TableCell,
  TableHead,
  TableRow,
} from '@/design'
import { getAgentRun, getDisruptionPlan, getTicketBrief, listAgentRuns, runTicketCopilot } from './api'
import { STAGE_LABEL } from './board'
import { SourceBadge } from './SourceBadge'
import type { AgentRunDetail, CopilotAction, Money, SourceRef } from './types'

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
      return <Card className="px-4 py-3"><EmptyState size="compact" icon={Sparkles} title="No agent brief for this ticket">The assistant writes one when it hands a case to operations.</EmptyState></Card>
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

  if (!data) return <Card className="px-4 py-3"><EmptyState size="compact" icon={Sparkles} title="No agent brief for this ticket">The assistant writes one when it hands a case to operations.</EmptyState></Card>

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
            <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-warning">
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
    return <EmptyState icon={Sparkles} title="No agent run linked yet">The assistant has not worked on this ticket.</EmptyState>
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
    return <EmptyState icon={Sparkles} title="No agent run linked yet">The assistant has not worked on this ticket.</EmptyState>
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
                  : 'bg-warning/10'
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

const COPILOT_ACTIONS: ReadonlyArray<{ ask: CopilotAction; label: string }> = [
  { ask: 'summarize', label: 'Summarise' },
  { ask: 'next_best_action', label: 'Next best action' },
  { ask: 'draft_reply', label: 'Draft reply' },
  { ask: 'investigate', label: 'Investigate' },
]

interface CopilotResultState {
  ticketId: string
  ask: CopilotAction
  detail: AgentRunDetail
}

function extractStringList(data: Record<string, unknown> | undefined, key: string): string[] {
  const raw = data?.[key]
  return Array.isArray(raw) ? raw.filter((item): item is string => typeof item === 'string' && item.length > 0) : []
}

function dedupeSources(detail: AgentRunDetail): SourceRef[] {
  const seen = new Set<string>()
  const out: SourceRef[] = []
  for (const finding of detail.findings ?? []) {
    if (!finding.source) continue
    const key = `${finding.source.kind}:${finding.source.ref}`
    if (!seen.has(key)) {
      seen.add(key)
      out.push(finding.source)
    }
  }
  return out
}

export function CopilotActions({ ticketId }: { ticketId: string }) {
  const queryClient = useQueryClient()
  const [result, setResult] = useState<CopilotResultState | null>(null)
  const [copiedRunId, setCopiedRunId] = useState<string | null>(null)

  const mutation = useMutation({
    mutationFn: async ({ ticketId: targetTicketId, ask }: { ticketId: string; ask: CopilotAction }) => {
      const started = await runTicketCopilot(targetTicketId, ask)
      const detail = await getAgentRun(started.run_id)
      return { ticketId: targetTicketId, ask, detail }
    },
    onSuccess: (next) => {
      setResult(next)
      setCopiedRunId(null)
      void queryClient.invalidateQueries({ queryKey: ['agent', 'runs', { ticketId: next.ticketId }] })
      if (next.ask === 'investigate') {
        void queryClient.invalidateQueries({ queryKey: ['agent', 'brief', next.ticketId] })
      }
    },
  })

  const isPendingForTicket = mutation.isPending && mutation.variables?.ticketId === ticketId
  const isErrorForTicket = mutation.isError && mutation.variables?.ticketId === ticketId
  const activeResult = result?.ticketId === ticketId ? result : null
  const primaryFinding = activeResult
    ? (activeResult.detail.findings ?? []).find(
        (f) => (f.data as Record<string, unknown> | undefined)?.ask === activeResult.ask,
      ) ?? activeResult.detail.findings?.[0]
    : undefined
  const primaryData = (primaryFinding?.data ?? undefined) as Record<string, unknown> | undefined
  const title = typeof primaryData?.title === 'string' ? primaryData.title : undefined
  const content = typeof primaryData?.content === 'string' ? primaryData.content : primaryFinding?.claim
  const draft = typeof primaryData?.draft === 'string' ? primaryData.draft : undefined
  const bullets = extractStringList(primaryData, 'bullets')
  const actions = extractStringList(primaryData, 'actions')
  const options = activeResult?.detail.options ?? []
  const sources = activeResult ? dedupeSources(activeResult.detail) : []
  const isCopied = Boolean(activeResult && copiedRunId === activeResult.detail.run.id)

  async function handleCopyDraft(text: string, runId: string) {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text)
        setCopiedRunId(runId)
      }
    } catch {
      // Clipboard write may be blocked in non-secure contexts.
    }
  }

  return (
    <Card>
      <CardHeader className="pb-2">
        <div className="flex items-center gap-2">
          <Sparkles aria-hidden className="size-4 text-accent" />
          <CardTitle>Copilot</CardTitle>
        </div>
        {activeResult && <Badge tone="neutral">{activeResult.detail.run.id}</Badge>}
      </CardHeader>
      <CardContent className="space-y-3 pt-2">
        <div className="flex flex-wrap gap-2">
          {COPILOT_ACTIONS.map(({ ask, label }) => {
            const isRunningThis = isPendingForTicket && mutation.variables?.ask === ask
            const isActive = activeResult?.ask === ask
            return (
              <Button
                key={ask}
                variant={isActive ? 'primary' : 'secondary'}
                size="sm"
                disabled={isPendingForTicket}
                onClick={() => mutation.mutate({ ticketId, ask })}
              >
                {isRunningThis && <Loader2 aria-hidden className="mr-1.5 size-3.5 animate-spin" />}
                {label}
              </Button>
            )
          })}
        </div>

        {isPendingForTicket && (
          <div className="space-y-2 rounded-md bg-sunken p-3" aria-live="polite">
            <Skeleton className="h-4 w-1/3" />
            <Skeleton className="h-12 w-full" />
          </div>
        )}

        {isErrorForTicket && (
          <p role="alert" className="text-sm text-danger">
            {mutation.error instanceof Error ? mutation.error.message : 'Copilot action failed.'}
          </p>
        )}

        {!isPendingForTicket && activeResult && content && (
          <div className="space-y-3 rounded-md bg-sunken p-3 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-medium text-muted">{title ?? activeResult.ask.replace('_', ' ')}</p>
              {draft && (
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => void handleCopyDraft(draft, activeResult.detail.run.id)}
                >
                  {isCopied ? (
                    <>
                      <Check aria-hidden className="mr-1 size-3.5" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy aria-hidden className="mr-1 size-3.5" />
                      Copy draft
                    </>
                  )}
                </Button>
              )}
            </div>

            {draft ? (
              <pre className="whitespace-pre-wrap rounded bg-canvas p-2.5 font-sans text-xs text-ink">{draft}</pre>
            ) : (
              <p className="text-xs text-ink">{content}</p>
            )}

            {bullets.length > 0 && (
              <ul className="list-disc space-y-1 pl-4 text-xs text-ink">
                {bullets.map((bullet, idx) => (
                  <li key={`${idx}-${bullet}`}>{bullet}</li>
                ))}
              </ul>
            )}

            {actions.length > 0 && (
              <ol className="list-decimal space-y-1 pl-4 text-xs text-ink">
                {actions.map((step, idx) => (
                  <li key={`${idx}-${step}`}>{step}</li>
                ))}
              </ol>
            )}

            {options.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-xs font-medium text-muted">Recommended options</p>
                <div className="space-y-1.5">
                  {options.map((option) => (
                    <div
                      key={option.id}
                      className="flex flex-wrap items-baseline justify-between gap-2 rounded bg-canvas p-2 text-xs"
                    >
                      <div>
                        <div className="flex items-center gap-1.5">
                          <span className="font-medium text-ink">{option.title}</span>
                          {option.recommended && <Badge tone="success">Recommended</Badge>}
                        </div>
                        <p className="text-muted">{option.explanation}</p>
                      </div>
                      {option.charge && <MoneyText value={option.charge} className="font-semibold text-ink" />}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {sources.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {sources.map((src, idx) => (
                  <SourceBadge key={`copilot-${src.kind}-${src.ref}-${idx}`} source={src} />
                ))}
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  )
}

export function BulkPlanPanel({ disruptionId }: { disruptionId: string }) {
  const [copiedKey, setCopiedKey] = useState<string | null>(null)
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['agent', 'disruption-plan', disruptionId],
    queryFn: () => getDisruptionPlan(disruptionId),
    retry: false,
  })

  async function handleCopyDraft(text: string, bookingRef: string) {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text)
        setCopiedKey(`${disruptionId}:${bookingRef}`)
      }
    } catch {
      // Clipboard write may be blocked in non-secure contexts.
    }
  }

  if (isLoading) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Bulk plan</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          <Skeleton className="h-4 w-2/3" />
          <Skeleton className="h-20 w-full" />
        </CardContent>
      </Card>
    )
  }

  if (isError) {
    if (error instanceof ApiError && error.problem.status === 404) {
      return <EmptyState title="No bulk plan available for this disruption" />
    }
    return (
      <Card>
        <CardContent>
          <p role="alert" className="text-sm text-danger">
            {error instanceof Error ? error.message : 'Could not load bulk disruption plan.'}
          </p>
        </CardContent>
      </Card>
    )
  }

  if (!data || data.items.length === 0) {
    return <EmptyState title="No affected bookings in this bulk plan" />
  }

  const stateTone =
    data.state === 'done' ? 'ok' : data.state === 'executing' || data.state === 'approved' ? 'accent' : 'warn'

  return (
    <Card className="mt-2">
      <CardHeader className="pb-2">
        <div className="flex flex-wrap items-center gap-2">
          <CardTitle>Bulk plan</CardTitle>
          <Badge tone={stateTone}>{data.state}</Badge>
          <Badge tone="neutral">
            {data.items.length} affected {data.items.length === 1 ? 'booking' : 'bookings'}
          </Badge>
        </div>
        <span className="font-mono text-xs text-muted">{data.id}</span>
      </CardHeader>

      <CardContent className="space-y-3 pt-2 text-sm">
        {data.items.map((item) => {
          const itemKey = `${disruptionId}:${item.booking_ref}`
          const isCopied = copiedKey === itemKey
          const quoteId = item.quote_id ?? item.recommended_option.quote_id
          return (
            <div key={item.booking_ref} className="space-y-2.5 rounded-md bg-sunken p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-semibold text-ink">{item.booking_ref}</span>
                  <Badge tone="neutral">{item.agency_id}</Badge>
                </div>
                {item.recommended_option.charge && (
                  <span className="text-xs text-muted">
                    Quote:{' '}
                    <MoneyText value={item.recommended_option.charge} className="font-semibold text-ink" />
                  </span>
                )}
              </div>

              <p className="text-xs text-ink">{item.issue}</p>

              <div className="rounded bg-canvas p-2.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-medium text-ink">{item.recommended_option.title}</span>
                    {item.recommended_option.recommended && <Badge tone="success">Recommended</Badge>}
                  </div>
                  {quoteId && <Badge tone="neutral">{quoteId}</Badge>}
                </div>
                <p className="mt-1 text-muted">{item.recommended_option.explanation}</p>
                {(item.recommended_option.constraints?.length ?? 0) > 0 && (
                  <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-warning">
                    {(item.recommended_option.constraints ?? []).map((constraint) => (
                      <li key={constraint}>{constraint}</li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs font-medium text-muted">Agency outreach draft</p>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => void handleCopyDraft(item.outreach_draft, item.booking_ref)}
                  >
                    {isCopied ? (
                      <>
                        <Check aria-hidden className="mr-1 size-3.5" />
                        Copied
                      </>
                    ) : (
                      <>
                        <Copy aria-hidden className="mr-1 size-3.5" />
                        Copy draft
                      </>
                    )}
                  </Button>
                </div>
                <p className="whitespace-pre-wrap rounded bg-canvas p-2.5 text-xs text-ink">{item.outreach_draft}</p>
              </div>
            </div>
          )
        })}
      </CardContent>
    </Card>
  )
}
