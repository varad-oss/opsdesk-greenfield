import { AlertCircle, CheckCircle2, Clock, Sparkles, Ticket } from 'lucide-react'
import { Link } from 'react-router'
import {
  Badge,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  cn,
  Disclosure,
  EmptyState,
  EntityRef,
  humanizeText,
  labelFor,
  MoneyText,
  Panel,
  type StepState,
  Stepper,
} from '@/design'
import {
  type BoardState,
  formatOperationError,
  handoffForIssue,
  operationsForIssue,
  operationStatusMeta,
  outcomeForIssue,
  STAGE_PLAIN,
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
          <CardTitle className="flex items-center gap-2">
            {labelFor(operation.type)} <EntityRef copy={false}>{operation.booking_ref}</EntityRef>
          </CardTitle>
          <Badge tone={meta.tone}>{meta.label}</Badge>
        </div>
        {(operation.attempts ?? 0) > 1 && <span className="text-xs text-muted">Tried {operation.attempts} times</span>}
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
            <span className="wrap-anywhere">
              <Badge tone="success">Refund started</Badge> {operation.refund_ref}
            </span>
          )}
          {operation.external_ref && <span className="wrap-anywhere">Supplier reference {operation.external_ref}</span>}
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
  const sources = [
    ...new Map(
      state.steps.flatMap((step) => step.sources ?? []).map((src) => [`${src.kind}-${src.ref}`, src] as const),
    ).values(),
  ]

  return (
    <section aria-label="Investigation board" className="flex flex-col gap-4">
      {/* Progress, in plain words */}
      {state.stage && (
        <Panel className="px-4 py-3">
          <Stepper label="Progress" steps={progressSteps(state.stage, stageIndex, Boolean(state.waiting))} />
        </Panel>
      )}

      {/* Waiting state */}
      {state.waiting && (
        <div
          role="status"
          className="flex items-start gap-2.5 rounded-lg border border-warning-line bg-warning-soft px-4 py-3 text-sm"
        >
          <Clock aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
          <div>
            <p className="font-semibold text-warning">
              {state.waiting.waiting_for === 'supplier'
                ? 'Waiting for the supplier'
                : state.waiting.waiting_for === 'approval'
                  ? 'Waiting for a TBO manager'
                  : 'Your decision is needed'}
            </p>
            <p className="text-ink">
              {state.waiting.waiting_for === 'supplier'
                ? 'We asked the supplier. This page updates when they reply.'
                : state.waiting.waiting_for === 'approval'
                  ? 'The charge needs a manager’s approval before it goes ahead.'
                  : 'Review the change below, then approve or decline it.'}
            </p>
          </div>
        </div>
      )}

      {/* What the assistant checked: distinct sources only; tool names stay in the staff trace */}
      {sources.length > 0 && (
        <Panel className="px-4 py-3">
          <Disclosure title="Sources checked" count={sources.length}>
            <div className="flex flex-wrap gap-1.5">
              {sources.map((src) => (
                <SourceBadge key={`${src.kind}-${src.ref}`} source={src} />
              ))}
            </div>
          </Disclosure>
        </Panel>
      )}

      {/* Grouped issues in ordinal order */}
      {orderedIssues.length === 0 ? (
        <Panel>
          <EmptyState icon={Sparkles} title="Nothing to show yet">
            Each problem you describe gets its own card here, with what the assistant found and what it suggests.
          </EmptyState>
        </Panel>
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
                <CardHeader className="flex-col items-start gap-2 pb-2">
                  <div className="flex min-w-0 items-start gap-2.5">
                    <span
                      aria-hidden
                      className="grid size-6 shrink-0 place-items-center rounded-full bg-sunken text-xs font-semibold text-muted tabular-nums"
                    >
                      {issue.ordinal}
                    </span>
                    <CardTitle className="pt-0.5 text-base">
                      <span className="sr-only">Issue {issue.ordinal}: </span>
                      {issue.summary}
                    </CardTitle>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5 pl-8">
                    <Badge tone="neutral">{labelFor(issue.intent_code)}</Badge>
                    <Badge
                      tone={
                        issue.status === 'resolved'
                          ? 'success'
                          : issue.status === 'awaiting_user' ||
                              issue.status === 'awaiting_external' ||
                              issue.status === 'handed_off'
                            ? 'warning'
                            : 'neutral'
                      }
                    >
                      {labelFor(issue.status)}
                    </Badge>
                  </div>
                </CardHeader>

                <CardContent className="space-y-3 pt-2">
                  {/* Resolved booking & references */}
                  {(resolvedBookings.length > 0 || (issue.entities?.references?.length ?? 0) > 0) && (
                    <div className="flex flex-wrap items-center gap-1.5 text-xs">
                      <span className="text-muted">{resolvedBookings.length > 1 ? 'Bookings' : 'Booking'}</span>
                      {resolvedBookings.map((ref) => (
                        <EntityRef key={ref}>{ref}</EntityRef>
                      ))}
                      {(issue.entities?.references ?? []).map((ref) => (
                        <EntityRef key={ref}>{ref}</EntityRef>
                      ))}
                    </div>
                  )}

                  {/* Missing / ambiguities */}
                  {((issue.missing?.length ?? 0) > 0 || (issue.ambiguities?.length ?? 0) > 0) && (
                    <div className="rounded-md border border-warning-line bg-warning-soft px-3 py-2 text-sm text-ink">
                      {(issue.missing?.length ?? 0) > 0 && <p>Still needed: {(issue.missing ?? []).map(labelFor).join(', ')}</p>}
                      {(issue.ambiguities?.length ?? 0) > 0 && (
                        <p>Not clear yet: {(issue.ambiguities ?? []).join(', ')}</p>
                      )}
                    </div>
                  )}

                  {/* Findings with authority-coloured source chips */}
                  {issueFindings.length > 0 && (
                    <Disclosure title="What the assistant found" count={issueFindings.length}>
                      <ul className="space-y-1.5">
                        {issueFindings.map((finding) => (
                          <li
                            key={finding.id}
                            className="flex flex-col gap-1 rounded-md border border-line bg-canvas p-2.5 text-xs"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <SourceBadge source={finding.source} />
                              <span className="text-muted tabular-nums">
                                {Math.round(finding.confidence * 100)}% sure
                              </span>
                            </div>
                            <p className="text-sm text-ink">{humanizeText(finding.claim)}</p>
                          </li>
                        ))}
                      </ul>
                    </Disclosure>
                  )}

                  {/* Options */}
                  {issueOptions.length > 0 && (
                    <div className="space-y-2">
                      <p className="text-sm font-medium">What you can do</p>
                      <ol className="space-y-2">
                        {issueOptions.map((opt) => (
                          <li
                            key={opt.id}
                            className={cn(
                              'rounded-md border px-3 py-2.5 text-sm',
                              opt.is_requested_action ? 'border-accent/60 bg-accent-soft/40' : 'border-line bg-surface',
                            )}
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <span className="font-semibold text-ink">
                                  {opt.rank}. {humanizeText(opt.title)}
                                </span>
                                {opt.is_requested_action && <Badge tone="info">You asked for this</Badge>}
                                {opt.is_retention_offer && <Badge tone="neutral">Alternative</Badge>}
                              </div>
                              {opt.charge && (
                                <MoneyText value={opt.charge} className="font-semibold text-ink" />
                              )}
                            </div>
                            <p className="mt-1 text-muted">{humanizeText(opt.explanation)}</p>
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
                        'flex items-start gap-2 rounded-md border px-3 py-2.5 text-sm',
                        outcome.tone === 'ok'
                          ? 'border-success-line bg-success-soft text-success'
                          : outcome.tone === 'danger'
                            ? 'border-danger-line bg-danger-soft text-danger'
                            : 'border-warning-line bg-warning-soft text-warning',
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
                        {outcome.detail && <p className="mt-0.5 text-ink wrap-anywhere">{humanizeText(outcome.detail)}</p>}
                        {outcome.kind === 'handed_off' && outcome.ticketId && (
                          <Link
                            to={`/agency/tickets/${outcome.ticketId}`}
                            className="mt-1 inline-block font-medium text-accent hover:underline"
                          >
                            Open the ticket
                          </Link>
                        )}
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
          <h3 className="text-sm font-semibold">Handed off to operations</h3>
          {unlinkedHandoffs.map((brief) => (
            <Card key={brief.id} className="border-warning-line">
              <CardHeader className="pb-2">
                <div className="flex items-center gap-2">
                  <Ticket aria-hidden className="size-4 text-warning" />
                  <CardTitle>
                    <Link to={`/agency/tickets/${brief.ticket_id}`} className="hover:text-accent hover:underline">
                      Open the ticket
                    </Link>
                  </CardTitle>
                </div>
                <Badge tone="warning">{labelFor('handed_off')}</Badge>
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
          <h3 className="text-sm font-semibold">Changes in progress</h3>
          {state.operations.map((op) => (
            <OperationProgressCard key={op.id} operation={op} />
          ))}
        </div>
      )}
    </section>
  )
}

/** The run's stages as stepper steps; while the run waits, its current stage reads as waiting. */
function progressSteps(stage: NonNullable<BoardState['stage']>, index: number, waiting: boolean) {
  const shown = STAGES.filter((s) => (s !== 'done' && s !== 'analyse_documents') || s === stage)
  return shown.map((s) => {
    const at = STAGES.indexOf(s)
    const state: StepState =
      stage === 'done' || at < index ? 'done' : at === index ? (waiting ? 'waiting' : 'current') : 'upcoming'
    return { label: s === 'converse' && waiting ? 'Waiting for your decision' : STAGE_PLAIN[s], state }
  })
}
