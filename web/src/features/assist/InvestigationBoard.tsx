import { AlertCircle, CheckCircle2, Clock, Layers, Ticket } from 'lucide-react'
import { Badge, Card, CardContent, CardHeader, CardTitle, cn, EmptyState, MoneyText } from '@/design'
import {
  type BoardState,
  formatOperationError,
  handoffForIssue,
  operationsForIssue,
  operationStatusMeta,
  outcomeForIssue,
  STAGE_LABEL,
  STAGES,
} from './board'
import { ConsentCard } from './ConsentCard'
import { SourceBadge } from './SourceBadge'
import type { ConsentRequest, Operation, OperationState } from './types'

type Props = {
  state: BoardState
  onConsentUpdated: (updated: ConsentRequest) => void
}

const OP_PROGRESS_STEPS: { state: OperationState; label: string }[] = [
  { state: 'awaiting_consent', label: 'Awaiting consent' },
  { state: 'executing', label: 'Executing' },
  { state: 'submitted', label: 'Submitted' },
  { state: 'confirmed', label: 'Confirmed' },
  { state: 'verified', label: 'Verified' },
]

function opStepIndex(state: OperationState): number {
  const idx = OP_PROGRESS_STEPS.findIndex((s) => s.state === state)
  if (idx !== -1) return idx
  if (state === 'consented' || state === 'awaiting_approval' || state === 'approved') return 0
  return -1
}

function OperationProgressCard({ operation }: { operation: Operation }) {
  const meta = operationStatusMeta(operation.state)
  const activeIndex = opStepIndex(operation.state)
  const errorText = formatOperationError(operation.last_error)

  return (
    <Card data-operation-state={operation.state}>
      <CardHeader className="pb-2">
        <div className="flex flex-wrap items-center gap-2">
          <CardTitle>
            {operation.type.replaceAll('_', ' ')} · {operation.booking_ref}
          </CardTitle>
          <Badge tone={meta.tone}>{meta.label}</Badge>
        </div>
        <span className="text-xs text-muted">Attempts: {operation.attempts ?? 0}</span>
      </CardHeader>
      <CardContent className="space-y-3 pt-2">
        <ol
          className="grid grid-cols-5 gap-1.5 text-center text-xs"
          aria-label={`Progress for ${operation.booking_ref}`}
        >
          {OP_PROGRESS_STEPS.map((step, index) => {
            const reached = activeIndex >= index
            const current = activeIndex === index
            return (
              <li
                key={step.state}
                aria-current={current ? 'step' : undefined}
                className={cn(
                  'rounded px-1.5 py-1 font-medium',
                  current
                    ? 'bg-accent text-white'
                    : reached
                      ? 'bg-success-soft text-success'
                      : 'bg-sunken text-muted',
                )}
              >
                {step.label}
              </li>
            )
          })}
        </ol>

        {(operation.state === 'failed' ||
          (Boolean(errorText) && operation.state !== 'verified' && operation.state !== 'compensated')) && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-md border border-danger bg-danger/10 px-3 py-2 text-xs text-danger"
          >
            <AlertCircle aria-hidden className="mt-0.5 size-4 shrink-0" />
            <span>{errorText ?? 'Operation failed before verification.'}</span>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
          <span>
            Charge: <MoneyText value={operation.quote.breakdown.charge} className="font-medium text-ink" />
          </span>
          <span>
            Refund: <MoneyText value={operation.quote.breakdown.refund} className="font-medium text-ink" />
          </span>
          {operation.refund_ref && (
            <Badge tone="accent">Refund initiated ({operation.refund_ref})</Badge>
          )}
          {operation.external_ref && <span>Supplier ref: {operation.external_ref}</span>}
        </div>
      </CardContent>
    </Card>
  )
}

export function InvestigationBoard({ state, onConsentUpdated }: Props) {
  const stageIndex = state.stage ? STAGES.indexOf(state.stage) : -1
  const orderedIssues = [...state.issues].sort((a, b) => a.ordinal - b.ordinal)
  const pendingConsentCount = state.consentRequests.filter((c) => c.state === 'pending').length
  const singlePending = pendingConsentCount === 1

  const linkedHandoffIds = new Set(
    orderedIssues.map((issue) => handoffForIssue(state, issue)?.id).filter((id): id is string => Boolean(id)),
  )
  const unlinkedHandoffs = state.handoffs.filter((h) => !linkedHandoffIds.has(h.id))

  return (
    <section aria-label="Investigation board" className="flex flex-col gap-4">
      {/* Stage indicator */}
      <Card>
        <CardContent className="py-3">
          <div className="mb-2 flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-muted">Agent stage</span>
            {state.stage && <Badge tone="accent">{STAGE_LABEL[state.stage]}</Badge>}
          </div>
          <ol className="flex flex-wrap gap-1.5" aria-label="Investigation stages">
            {STAGES.map((stage, idx) => {
              const isCurrent = state.stage === stage
              const isDone = stageIndex > idx || state.stage === 'done'
              return (
                <li
                  key={stage}
                  aria-current={isCurrent ? 'step' : undefined}
                  className={cn(
                    'rounded px-2 py-0.5 text-xs font-medium',
                    isCurrent
                      ? 'bg-accent text-white'
                      : isDone
                        ? 'bg-success-soft text-success'
                        : 'bg-sunken text-muted',
                  )}
                >
                  {STAGE_LABEL[stage]}
                </li>
              )
            })}
          </ol>
        </CardContent>
      </Card>

      {/* Waiting state */}
      {state.waiting && (
        <div
          role="status"
          className="flex items-start gap-2.5 rounded-lg border border-warning bg-warning-soft px-3.5 py-2.5 text-sm text-warning"
        >
          <Clock aria-hidden className="mt-0.5 size-4 shrink-0" />
          <div>
            <p className="font-semibold">
              {state.waiting.waiting_for === 'supplier'
                ? 'Waiting for supplier…'
                : state.waiting.waiting_for === 'approval'
                  ? 'Waiting for approval…'
                  : 'Waiting for you…'}
            </p>
            <p className="text-xs text-ink">{state.waiting.detail}</p>
          </div>
        </div>
      )}

      {/* Steps source strip */}
      {state.steps.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle>Checks completed ({state.steps.length})</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-1.5 pt-1">
            {state.steps.flatMap((step) => {
              const sources = step.sources ?? []
              return sources.length > 0
                ? sources.map((src, idx) => (
                    <SourceBadge key={`${step.id}-${src.ref}-${idx}`} source={src} />
                  ))
                : [
                    <Badge key={step.id} tone={step.status === 'error' ? 'danger' : 'neutral'}>
                      {step.name}
                    </Badge>,
                  ]
            })}
          </CardContent>
        </Card>
      )}

      {/* Grouped issues in ordinal order */}
      {orderedIssues.length === 0 ? (
        <EmptyState title="Investigation board">
          Identified issues, verified evidence, resolution options, and consent cards will appear here live.
        </EmptyState>
      ) : (
        <div className="space-y-3" aria-label="Identified issues">
          {orderedIssues.map((issue) => {
            const issueFindings = state.findings.filter((f) => f.issue_id === issue.id)
            const issueOptions = state.options
              .filter((o) => o.issue_id === issue.id)
              .sort((a, b) => a.rank - b.rank)
            const issueConsents = state.consentRequests.filter((c) => c.issue_id === issue.id)
            const issueOps = operationsForIssue(state, issue)
            const outcome = outcomeForIssue(state, issue)
            const resolvedBookings = Array.from(
              new Set([
                ...(issue.entities?.booking_refs ?? []),
                ...issueOps.map((op) => op.booking_ref),
              ]),
            )

            return (
              <Card key={issue.id} data-issue-ordinal={issue.ordinal}>
                <CardHeader className="pb-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Layers aria-hidden className="size-4 text-accent" />
                    <CardTitle>
                      #{issue.ordinal} · {issue.summary}
                    </CardTitle>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge tone="accent">{issue.intent_code}</Badge>
                    <Badge
                      tone={
                        issue.status === 'resolved'
                          ? 'ok'
                          : issue.status === 'awaiting_user' ||
                              issue.status === 'awaiting_external' ||
                              issue.status === 'handed_off'
                            ? 'warn'
                            : 'neutral'
                      }
                    >
                      {issue.status}
                    </Badge>
                  </div>
                </CardHeader>

                <CardContent className="space-y-3 pt-2">
                  {/* Resolved booking & references */}
                  {(resolvedBookings.length > 0 || (issue.entities?.references?.length ?? 0) > 0) && (
                    <div className="flex flex-wrap items-center gap-1.5 text-xs">
                      <span className="text-muted">Booking:</span>
                      {resolvedBookings.map((ref) => (
                        <Badge key={ref} tone="neutral">
                          {ref}
                        </Badge>
                      ))}
                      {(issue.entities?.references ?? []).map((ref) => (
                        <Badge key={ref} tone="neutral">
                          {ref}
                        </Badge>
                      ))}
                    </div>
                  )}

                  {/* Missing / ambiguities */}
                  {((issue.missing?.length ?? 0) > 0 || (issue.ambiguities?.length ?? 0) > 0) && (
                    <div className="rounded-md bg-warning-soft p-2.5 text-xs text-warning">
                      {(issue.missing?.length ?? 0) > 0 && <p>Missing: {(issue.missing ?? []).join(', ')}</p>}
                      {(issue.ambiguities?.length ?? 0) > 0 && (
                        <p>Ambiguities: {(issue.ambiguities ?? []).join(', ')}</p>
                      )}
                    </div>
                  )}

                  {/* Findings with authority-coloured source chips */}
                  {issueFindings.length > 0 && (
                    <div className="space-y-2">
                      <p className="text-xs font-medium text-muted">Evidence & checks</p>
                      <ul className="space-y-1.5">
                        {issueFindings.map((finding) => (
                          <li
                            key={finding.id}
                            className="flex flex-col gap-1 rounded-md border border-line bg-canvas p-2.5 text-xs"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <SourceBadge source={finding.source} />
                              <span className="text-muted">
                                Confidence {Math.round(finding.confidence * 100)}%
                              </span>
                            </div>
                            <p className="text-ink">{finding.claim}</p>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {/* Options */}
                  {issueOptions.length > 0 && (
                    <div className="space-y-2">
                      <p className="text-xs font-medium text-muted">Options</p>
                      <ol className="space-y-2">
                        {issueOptions.map((opt) => (
                          <li
                            key={opt.id}
                            className={cn(
                              'rounded-md border p-2.5 text-xs',
                              opt.is_requested_action ? 'border-accent bg-accent-soft/30' : 'border-line bg-surface',
                            )}
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <span className="font-semibold text-ink">
                                  {opt.rank}. {opt.title}
                                </span>
                                {opt.is_requested_action && <Badge tone="accent">You asked for this</Badge>}
                                {opt.is_retention_offer && <Badge tone="ok">Alternative</Badge>}
                              </div>
                              {opt.charge && (
                                <MoneyText value={opt.charge} className="font-semibold text-ink" />
                              )}
                            </div>
                            <p className="mt-1 text-muted">{opt.explanation}</p>
                            {(opt.constraints?.length ?? 0) > 0 && (
                              <p className="mt-1 text-xs text-muted">{(opt.constraints ?? []).join(' · ')}</p>
                            )}
                          </li>
                        ))}
                      </ol>
                    </div>
                  )}

                  {/* Consent cards (superseded + active) */}
                  {issueConsents.length > 0 && (
                    <div className="space-y-2">
                      {issueConsents.map((consent) => (
                        <ConsentCard
                          key={consent.id}
                          consent={consent}
                          operation={state.operations.find((op) => op.id === consent.operation_id)}
                          singlePending={singlePending}
                          onUpdated={onConsentUpdated}
                        />
                      ))}
                    </div>
                  )}

                  {/* Outcome */}
                  {outcome && (
                    <div
                      data-issue-outcome={outcome.kind}
                      className={cn(
                        'flex items-start gap-2 rounded-md border px-3 py-2 text-xs',
                        outcome.tone === 'ok'
                          ? 'border-success/40 bg-success-soft text-success'
                          : outcome.tone === 'danger'
                            ? 'border-danger/50 bg-danger/10 text-danger'
                            : 'border-warning/50 bg-warning-soft text-warning',
                      )}
                    >
                      {outcome.kind === 'handed_off' ? (
                        <Ticket aria-hidden className="mt-0.5 size-4 shrink-0" />
                      ) : outcome.kind === 'failed' ? (
                        <AlertCircle aria-hidden className="mt-0.5 size-4 shrink-0" />
                      ) : (
                        <CheckCircle2 aria-hidden className="mt-0.5 size-4 shrink-0" />
                      )}
                      <div>
                        <p className="font-semibold">{outcome.label}</p>
                        {outcome.detail && <p className="mt-0.5 text-ink">{outcome.detail}</p>}
                      </div>
                    </div>
                  )}
                </CardContent>
              </Card>
            )
          })}
        </div>
      )}

      {/* Unlinked hand-offs (e.g. when NLU failed before identifying issues) */}
      {unlinkedHandoffs.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-xs font-semibold tracking-wide text-muted uppercase">Handed off to operations</h3>
          {unlinkedHandoffs.map((brief) => (
            <Card key={brief.id} className="border-warning/60">
              <CardHeader className="pb-2">
                <div className="flex items-center gap-2">
                  <Ticket aria-hidden className="size-4 text-warning" />
                  <CardTitle>Handed off · {brief.ticket_id}</CardTitle>
                </div>
                <Badge tone="warn">handed_off</Badge>
              </CardHeader>
              <CardContent className="pt-1 text-xs text-ink">
                <p>{brief.current_state}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {/* Operations progress */}
      {state.operations.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-xs font-semibold tracking-wide text-muted uppercase">Operation progress</h3>
          {state.operations.map((op) => (
            <OperationProgressCard key={op.id} operation={op} />
          ))}
        </div>
      )}
    </section>
  )
}
