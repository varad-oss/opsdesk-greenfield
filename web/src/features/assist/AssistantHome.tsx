import { useMutation, useQuery } from '@tanstack/react-query'
import { MessageSquarePlus, MessagesSquare } from 'lucide-react'
import { Link, useNavigate } from 'react-router'
import { Badge, Button, EmptyState, labelFor, PageContainer, PageHeader, Panel, Skeleton } from '@/design'
import { createAssistSession, listAssistSessions } from './api'

export function AssistantHome() {
  const navigate = useNavigate()
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['assist', 'sessions'],
    queryFn: listAssistSessions,
  })

  const createMutation = useMutation({
    mutationFn: createAssistSession,
    onSuccess: (session) => {
      navigate(`/agency/assist/${session.id}`)
    },
  })

  const sessions = data?.items ?? []

  return (
    <PageContainer size="narrow">
      <PageHeader
        title="Assistant"
        description="Ask about cancellations, refunds, waivers or special assistance across your bookings."
        actions={
          <Button onClick={() => createMutation.mutate()} disabled={createMutation.isPending}>
            <MessageSquarePlus aria-hidden /> New conversation
          </Button>
        }
      />

      {isLoading ? (
        <div className="space-y-3">
          <Skeleton className="h-16 w-full" />
          <Skeleton className="h-16 w-full" />
        </div>
      ) : isError ? (
        <p role="alert" className="text-sm text-danger">
          {error instanceof Error ? error.message : 'Could not load conversations.'}
        </p>
      ) : sessions.length === 0 ? (
        <Panel>
          <EmptyState
            icon={MessagesSquare}
            title="No conversations yet"
            action={
              <Button variant="secondary" onClick={() => createMutation.mutate()} disabled={createMutation.isPending}>
                Start a conversation
              </Button>
            }
          >
            Describe a booking problem in your own words. The assistant checks the booking, the policy and the supplier,
            then tells you what it found.
          </EmptyState>
        </Panel>
      ) : (
        <Panel className="overflow-hidden">
          <ul className="divide-y divide-line">
            {sessions.map((session) => {
              const tickets = session.ticket_ids?.length ?? 0
              return (
                <li key={session.id} className="relative flex items-center gap-4 px-4 py-3 transition-colors duration-150 hover:bg-sunken/70">
                  <MessagesSquare aria-hidden className="size-4 shrink-0 text-muted" />
                  <div className="min-w-0 flex-1">
                    <Link to={`/agency/assist/${session.id}`} className="font-medium after:absolute after:inset-0 hover:text-accent">
                      Conversation of {DAY.format(new Date(session.created_at))}
                    </Link>
                    <p className="text-meta text-muted">
                      Started {TIME.format(new Date(session.created_at))}
                      {' · '}
                      {tickets === 0 ? 'No tickets raised' : `${tickets} ${tickets === 1 ? 'ticket' : 'tickets'} raised`}
                    </p>
                  </div>
                  <Badge tone={TONE[session.status]}>{labelFor(session.status)}</Badge>
                </li>
              )
            })}
          </ul>
        </Panel>
      )}
    </PageContainer>
  )
}

const DAY = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short' })
const TIME = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit' })
const TONE = { active: 'info', waiting_user: 'warning', waiting_external: 'neutral', closed: 'plain' } as const
