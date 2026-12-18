import { useMutation, useQuery } from '@tanstack/react-query'
import { ArrowLeft, Paperclip, Send } from 'lucide-react'
import { type KeyboardEvent, useEffect, useMemo, useReducer, useState } from 'react'
import { Link, useParams } from 'react-router'
import { useSse } from '@/api/sse'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, cn, Skeleton, Textarea } from '@/design'
import { getAssistSession, sendAssistMessage } from './api'
import { boardReducer, type BoardState, initialBoardState } from './board'
import { InvestigationBoard } from './InvestigationBoard'
import type { AgentMessage, AgentStreamEvent, AssistSessionView, ConsentRequest } from './types'

type LocalAction =
  | { type: 'hydrate'; view: AssistSessionView }
  | { type: 'stream'; event: AgentStreamEvent }
  | { type: 'user_message'; message: AgentMessage; runId: string }
  | { type: 'consent_updated'; consent: ConsentRequest }

function pageReducer(state: BoardState, action: LocalAction): BoardState {
  switch (action.type) {
    case 'hydrate': {
      const base = initialBoardState(action.view)
      if (state.session?.id === action.view.session.id) {
        // Preserve live stream updates that arrived while hydrating.
        return {
          ...base,
          ...state,
          session: action.view.session,
          messages: state.messages.length >= base.messages.length ? state.messages : base.messages,
        }
      }
      return base
    }
    case 'stream':
      return boardReducer(state, action.event)
    case 'user_message':
      return {
        ...state,
        messages: [...state.messages, action.message],
        activeRunId: action.runId,
        waiting: null,
      }
    case 'consent_updated':
      return boardReducer(state, { event: 'consent.requested', data: action.consent })
  }
}

export function AssistantPage() {
  const { sessionId } = useParams<{ sessionId: string }>()
  const [draft, setDraft] = useState('')
  const [state, dispatch] = useReducer(pageReducer, undefined, () => initialBoardState())

  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['assist', 'session', sessionId],
    queryFn: () => getAssistSession(sessionId!),
    enabled: Boolean(sessionId),
  })

  useEffect(() => {
    if (data) dispatch({ type: 'hydrate', view: data })
  }, [data])

  const sseHandlers = useMemo(
    () => ({
      'run.started': (payload: Extract<AgentStreamEvent, { event: 'run.started' }>['data']) =>
        dispatch({ type: 'stream', event: { event: 'run.started', data: payload } }),
      'stage.changed': (payload: Extract<AgentStreamEvent, { event: 'stage.changed' }>['data']) =>
        dispatch({ type: 'stream', event: { event: 'stage.changed', data: payload } }),
      'issue.identified': (payload: Extract<AgentStreamEvent, { event: 'issue.identified' }>['data']) =>
        dispatch({ type: 'stream', event: { event: 'issue.identified', data: payload } }),
      'step.completed': (payload: Extract<AgentStreamEvent, { event: 'step.completed' }>['data']) =>
        dispatch({ type: 'stream', event: { event: 'step.completed', data: payload } }),
      'finding.added': (payload: Extract<AgentStreamEvent, { event: 'finding.added' }>['data']) =>
        dispatch({ type: 'stream', event: { event: 'finding.added', data: payload } }),
      'document.analyzed': (payload: Extract<AgentStreamEvent, { event: 'document.analyzed' }>['data']) =>
        dispatch({ type: 'stream', event: { event: 'document.analyzed', data: payload } }),
      'options.presented': (payload: Extract<AgentStreamEvent, { event: 'options.presented' }>['data']) =>
        dispatch({ type: 'stream', event: { event: 'options.presented', data: payload } }),
      'consent.requested': (payload: Extract<AgentStreamEvent, { event: 'consent.requested' }>['data']) =>
        dispatch({ type: 'stream', event: { event: 'consent.requested', data: payload } }),
      'operation.updated': (payload: Extract<AgentStreamEvent, { event: 'operation.updated' }>['data']) =>
        dispatch({ type: 'stream', event: { event: 'operation.updated', data: payload } }),
      'assistant.message': (payload: Extract<AgentStreamEvent, { event: 'assistant.message' }>['data']) =>
        dispatch({ type: 'stream', event: { event: 'assistant.message', data: payload } }),
      'handoff.created': (payload: Extract<AgentStreamEvent, { event: 'handoff.created' }>['data']) =>
        dispatch({ type: 'stream', event: { event: 'handoff.created', data: payload } }),
      'run.waiting': (payload: Extract<AgentStreamEvent, { event: 'run.waiting' }>['data']) =>
        dispatch({ type: 'stream', event: { event: 'run.waiting', data: payload } }),
      'run.completed': (payload: Extract<AgentStreamEvent, { event: 'run.completed' }>['data']) =>
        dispatch({ type: 'stream', event: { event: 'run.completed', data: payload } }),
      'run.failed': (payload: Extract<AgentStreamEvent, { event: 'run.failed' }>['data']) =>
        dispatch({ type: 'stream', event: { event: 'run.failed', data: payload } }),
    }),
    [],
  )

  useSse(sessionId ? `/api/v1/assist/sessions/${encodeURIComponent(sessionId)}/stream` : null, sseHandlers)

  const sendMutation = useMutation({
    mutationFn: (content: string) => sendAssistMessage(sessionId!, content),
    onSuccess: ({ message, run_id }) => {
      dispatch({ type: 'user_message', message, runId: run_id })
      setDraft('')
    },
  })

  const isRunActive = state.activeRunId !== null || sendMutation.isPending

  const handleSend = () => {
    const trimmed = draft.trim()
    if (!trimmed || isRunActive || !sessionId) return
    sendMutation.mutate(trimmed)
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
          <h1 className="text-lg font-semibold">Session {sessionId}</h1>
        </div>
        {isRunActive && <Badge tone="accent">Investigating…</Badge>}
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]">
        {/* Left pane: conversation */}
        <Card className="flex min-h-[34rem] flex-col">
          <CardHeader className="border-b border-line pb-3">
            <CardTitle>Conversation</CardTitle>
            <span className="text-xs text-muted">{state.messages.length} messages</span>
          </CardHeader>

          <CardContent className="flex flex-1 flex-col gap-3 overflow-y-auto">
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
                        'max-w-[85%] rounded-lg px-3.5 py-2.5 text-sm whitespace-pre-wrap',
                        isUser ? 'bg-accent text-white' : 'border border-line bg-canvas text-ink',
                      )}
                    >
                      <p>{msg.content}</p>
                      <p className={cn('mt-1 text-[11px]', isUser ? 'text-white/80' : 'text-muted')}>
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
              <Button variant="secondary" size="sm" disabled title="Attachments coming soon">
                <Paperclip aria-hidden /> Attach
              </Button>
              <Button size="sm" onClick={handleSend} disabled={isRunActive || !draft.trim()}>
                <Send aria-hidden /> Send
              </Button>
            </div>
          </div>
        </Card>

        {/* Right pane: investigation board */}
        <InvestigationBoard
          state={state}
          onConsentUpdated={(consent) => dispatch({ type: 'consent_updated', consent })}
        />
      </div>
    </div>
  )
}
