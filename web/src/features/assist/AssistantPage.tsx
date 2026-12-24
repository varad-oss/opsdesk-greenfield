import { useMutation, useQuery } from '@tanstack/react-query'
import { AlertTriangle, ArrowLeft, Paperclip, RotateCcw, Send, Ticket } from 'lucide-react'
import { type KeyboardEvent, useCallback, useEffect, useReducer, useState } from 'react'
import { Link, useParams } from 'react-router'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, cn, humanizeText, Skeleton, Textarea } from '@/design'
import { getAssistSession, sendAssistMessage } from './api'
import {
  boardReducer,
  type BoardState,
  extractClarificationCandidates,
  hydrateBoardState,
  initialBoardState,
  STAGE_PLAIN,
} from './board'
import { InvestigationBoard } from './InvestigationBoard'
import type { AgentMessage, AssistSessionView, ConsentRequest } from './types'
import { type StreamEnvelope, useAssistStream } from './useAssistStream'

type LocalAction =
  | { type: 'hydrate'; view: AssistSessionView; authoritative: boolean }
  | { type: 'stream'; event: StreamEnvelope }
  | { type: 'user_message'; message: AgentMessage; runId: string }
  | { type: 'consent_updated'; consent: ConsentRequest }

function pageReducer(state: BoardState, action: LocalAction): BoardState {
  switch (action.type) {
    case 'hydrate':
      return hydrateBoardState(state, action.view, action.authoritative)
    case 'stream':
      return boardReducer(state, action.event)
    case 'user_message': {
      const exists = state.messages.some((m) => m.id === action.message.id)
      return {
        ...state,
        messages: exists ? state.messages : [...state.messages, action.message],
        activeRunId: action.runId,
        waiting: null,
        lastRunStatus: 'running',
      }
    }
    case 'consent_updated': {
      const next = boardReducer(state, { event: 'consent.requested', data: action.consent })
      const stillPending = next.consentRequests.some((c) => c.state === 'pending')
      return stillPending ? next : { ...next, waiting: null }
    }
  }
}

export function AssistantPage() {
  const { sessionId } = useParams<{ sessionId: string }>()
  const [draft, setDraft] = useState('')
  const [lastAttemptedMessage, setLastAttemptedMessage] = useState<string | null>(null)
  const [state, dispatch] = useReducer(pageReducer, undefined, () => initialBoardState())

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['assist', 'session', sessionId],
    queryFn: () => getAssistSession(sessionId!),
    enabled: Boolean(sessionId),
  })

  useEffect(() => {
    if (data) dispatch({ type: 'hydrate', view: data, authoritative: false })
  }, [data])

  // After a run ends or the stream reconnects, the server's view replaces what the stream rebuilt.
  // Applied from the refetch itself: when the view has not changed, the query keeps the same `data`
  // object and the effect above would not run, leaving a replayed history (a pending consent, an
  // issue still waiting) on screen.
  const triggerAuthoritativeRefetch = useCallback(() => {
    void refetch().then((result) => {
      if (result.data) dispatch({ type: 'hydrate', view: result.data, authoritative: true })
    })
  }, [refetch])

  const handleStreamEvent = useCallback(
    (event: StreamEnvelope) => {
      dispatch({ type: 'stream', event })
      if (event.event === 'run.completed' || event.event === 'run.failed') {
        triggerAuthoritativeRefetch()
      }
    },
    [triggerAuthoritativeRefetch],
  )

  useAssistStream(
    sessionId && data ? `/api/v1/assist/sessions/${encodeURIComponent(sessionId)}/stream` : null,
    {
      onEvent: handleStreamEvent,
      onReconnect: triggerAuthoritativeRefetch,
    },
  )

  const sendMutation = useMutation({
    mutationFn: (content: string) => {
      setLastAttemptedMessage(content)
      return sendAssistMessage(sessionId!, content)
    },
    onSuccess: ({ message, run_id }) => {
      dispatch({ type: 'user_message', message, runId: run_id })
      setDraft('')
    },
  })

  const isRunActive = state.activeRunId !== null || sendMutation.isPending
  const isWaitingUser =
    !isRunActive &&
    (state.waiting?.waiting_for === 'user' ||
      state.session?.status === 'waiting_user' ||
      state.consentRequests.some((c) => c.state === 'pending'))
  const isWaitingExternal =
    !isRunActive &&
    !isWaitingUser &&
    (state.waiting?.waiting_for === 'supplier' ||
      state.waiting?.waiting_for === 'approval' ||
      state.session?.status === 'waiting_external')
  const isRunFailed = !isRunActive && (state.lastRunStatus === 'failed' || sendMutation.isError)
  const hasHandedOffIssue = state.issues.some((i) => i.status === 'handed_off')
  const handoffTicketIds = Array.from(
    new Set([
      ...state.handoffs.map((h) => h.ticket_id),
      ...(state.lastRunStatus === 'handed_off' || hasHandedOffIssue
        ? (state.session?.ticket_ids ?? [])
        : []),
    ]),
  )
  const isHandedOff =
    !isRunActive &&
    !isRunFailed &&
    !isWaitingUser &&
    !isWaitingExternal &&
    (state.lastRunStatus === 'handed_off' || hasHandedOffIssue || handoffTicketIds.length > 0)

  const clarificationCandidates = isRunActive ? [] : extractClarificationCandidates(state)

  const lastUserMessageContent =
    lastAttemptedMessage ??
    [...state.messages].reverse().find((m) => m.role === 'user')?.content ??
    null

  const handleSend = () => {
    const trimmed = draft.trim()
    if (!trimmed || isRunActive || !sessionId) return
    sendMutation.mutate(trimmed)
  }

  const handleQuickReply = (bookingRef: string) => {
    if (isRunActive || !sessionId) return
    sendMutation.mutate(bookingRef)
  }

  const handleRetry = () => {
    if (!lastUserMessageContent || isRunActive || !sessionId) return
    sendMutation.mutate(lastUserMessageContent)
  }

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      handleSend()
    }
  }

  if (isLoading) {
    return (
      <div className="grid gap-4 lg:grid-cols-2">
        <Skeleton className="h-[32rem]" />
        <Skeleton className="h-[32rem]" />
      </div>
    )
  }

  const startedAt = data?.session.created_at
    ? new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short' }).format(new Date(data.session.created_at))
    : null
  if (isError) {
    return (
      <p role="alert" className="text-sm text-danger">
        {error instanceof Error ? error.message : 'Could not load conversation.'}
      </p>
    )
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-3">
          <Link
            to="/agency/assist"
            className="inline-flex items-center gap-1 text-sm text-muted hover:text-ink"
          >
            <ArrowLeft aria-hidden className="size-4" /> Conversations
          </Link>
          <h1 className="text-xl font-[650] tracking-tight sm:text-2xl">
            {startedAt ? `Conversation of ${startedAt}` : 'Conversation'}
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2" role="status" aria-live="polite">
          {isRunActive && (
            <Badge tone="info">
              {state.stage ? `Working · ${STAGE_PLAIN[state.stage]}…` : 'Working…'}
            </Badge>
          )}
          {isWaitingUser && <Badge tone="warning">Waiting for you</Badge>}
          {isWaitingExternal && (
            <Badge tone="warning">
              {state.waiting?.waiting_for === 'approval' ? 'Waiting for approval' : 'Waiting for supplier'}
            </Badge>
          )}
          {isHandedOff && (
            <Badge tone="warning">
              <Ticket aria-hidden />
              {handoffTicketIds.length > 1
                ? `${handoffTicketIds.length} tickets raised for operations`
                : 'Handed off to operations'}
            </Badge>
          )}
          {isRunFailed && <Badge tone="danger">Failed</Badge>}
        </div>
      </div>

      {isRunFailed && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-danger-line bg-danger-soft px-4 py-3 text-sm text-danger"
        >
          <div className="flex items-center gap-2">
            <AlertTriangle aria-hidden className="size-4 shrink-0" />
            <span>
              {sendMutation.isError && sendMutation.error instanceof Error
                ? sendMutation.error.message
                : 'The run failed before finishing. You can retry your last message.'}
            </span>
          </div>
          {lastUserMessageContent && (
            <Button size="sm" variant="secondary" onClick={handleRetry} disabled={sendMutation.isPending}>
              <RotateCcw aria-hidden /> Retry
            </Button>
          )}
        </div>
      )}


      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]">
        {/* Left pane: conversation, kept in view while the board scrolls */}
        <Card className="flex min-h-[28rem] flex-col lg:sticky lg:top-20 lg:h-[calc(100dvh-7rem)]">
          <CardHeader className="border-b border-line pb-3">
            <CardTitle>Conversation</CardTitle>
            <span className="text-xs text-muted tabular-nums">
              {state.messages.length} {state.messages.length === 1 ? 'message' : 'messages'}
            </span>
          </CardHeader>

          <CardContent
            role="log"
            aria-live="polite"
            aria-relevant="additions"
            aria-label="Conversation transcript"
            // Scrolls on its own on wide screens, so keyboard users need to be able to focus it.
            tabIndex={0}
            className="flex flex-1 flex-col gap-3 overflow-y-auto focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
          >
            {state.messages.length === 0 ? (
              <p className="my-auto text-center text-sm text-muted">
                Describe your booking issue, cancellation, refund, or special request below.
              </p>
            ) : (
              state.messages.map((msg) => {
                const isUser = msg.role === 'user'
                return (
                  <div key={msg.id} className={cn('flex', isUser ? 'justify-end' : 'justify-start')}>
                    <div
                      className={cn(
                        'max-w-[85%] rounded-lg px-3.5 py-2.5 text-sm whitespace-pre-wrap wrap-anywhere',
                        isUser ? 'bg-band text-on-band' : 'border border-line bg-canvas text-ink',
                      )}
                    >
                      <p>{isUser ? msg.content : humanizeText(msg.content)}</p>
                      <p className={cn('mt-1 text-xs', isUser ? 'text-on-band-muted' : 'text-muted')}>
                        {new Date(msg.created_at).toLocaleTimeString('en-IN', {
                          hour: '2-digit',
                          minute: '2-digit',
                        })}
                      </p>
                    </div>
                  </div>
                )
              })
            )}
          </CardContent>

          {/* Clarifying question quick-reply buttons */}
          {clarificationCandidates.length > 0 && (
            <div
              role="group"
              aria-label="Choose a booking"
              className="border-t border-line bg-sunken/50 px-3 py-2.5"
            >
              <p className="mb-1.5 text-xs font-medium text-muted">Quick reply — select a booking:</p>
              <div className="flex flex-wrap gap-2">
                {clarificationCandidates.map((cand) => (
                  <Button
                    key={cand.ref}
                    size="sm"
                    variant="secondary"
                    disabled={isRunActive}
                    onClick={() => handleQuickReply(cand.ref)}
                  >
                    {cand.label}
                  </Button>
                ))}
              </div>
            </div>
          )}

          <div className="border-t border-line p-3">
            <Textarea
              aria-label="Message"
              placeholder="Write a message… (Enter to send, Shift+Enter for new line)"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={handleKeyDown}
              disabled={isRunActive}
              className="min-h-20"
            />
            <div className="mt-2 flex items-center justify-between gap-2">
              <Button variant="secondary" size="sm" disabled disabledReason="Attachments are not available in the assistant yet">
                <Paperclip aria-hidden /> Attach
              </Button>
              <Button
                size="sm"
                onClick={handleSend}
                disabled={isRunActive || !draft.trim()}
                disabledReason={isRunActive ? 'The assistant is still working' : 'Write a message first'}
              >
                <Send aria-hidden /> Send
              </Button>
            </div>
          </div>
        </Card>

        {/* Right pane: investigation board */}
        <InvestigationBoard
          state={state}
          onConsentUpdated={(consent) => {
            sendMutation.reset()
            dispatch({ type: 'consent_updated', consent })
          }}
        />
      </div>
    </div>
  )
}
