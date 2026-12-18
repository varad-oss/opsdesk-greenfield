import { useMutation, useQuery } from '@tanstack/react-query'
import { MessageSquarePlus, MessagesSquare } from 'lucide-react'
import { Link, useNavigate } from 'react-router'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, EmptyState, Skeleton } from '@/design'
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
    <div className="mx-auto max-w-4xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Agency Assistant</h1>
          <p className="text-sm text-muted">
            Ask about cancellations, refunds, waivers, or special assistance across your bookings.
          </p>
        </div>
        <Button onClick={() => createMutation.mutate()} disabled={createMutation.isPending}>
          <MessageSquarePlus aria-hidden /> New conversation
        </Button>
      </div>

      {isLoading ? (
        <div className="space-y-3">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-20 w-full" />
        </div>
      ) : isError ? (
        <p role="alert" className="text-sm text-danger">
          {error instanceof Error ? error.message : 'Could not load conversations.'}
        </p>
      ) : sessions.length === 0 ? (
        <EmptyState title="No conversations yet">
          Start a new conversation to investigate bookings, refunds, or disruptions with OpsDesk AI.
        </EmptyState>
      ) : (
        <div className="space-y-3">
          {sessions.map((session) => (
            <Link key={session.id} to={`/agency/assist/${session.id}`} className="block">
              <Card className="transition-colors hover:border-accent">
                <CardHeader className="pb-2">
                  <div className="flex items-center gap-2">
                    <MessagesSquare aria-hidden className="size-4 text-accent" />
                    <CardTitle>{session.id}</CardTitle>
                  </div>
                  <Badge
                    tone={
                      session.status === 'active'
                        ? 'accent'
                        : session.status === 'waiting_user' || session.status === 'waiting_external'
                          ? 'warn'
                          : 'neutral'
                    }
                  >
                    {session.status}
                  </Badge>
                </CardHeader>
                <CardContent className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs text-muted">
                  <span>Started {new Date(session.created_at).toLocaleString('en-IN')}</span>
                  <span>
                    {(session.ticket_ids?.length ?? 0) > 0
                      ? `Linked tickets: ${(session.ticket_ids ?? []).join(', ')}`
                      : 'No linked tickets yet'}
                  </span>
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </div>
  )
}
