import { Skeleton } from '@/design'
import { useTimeline } from './api'
import { formatTime } from './format'
import { LoadError } from './parts'

type Props = { ticketId: string; userName: (id: string) => string }

/** Everything that happened to the ticket, newest first. */
export function History({ ticketId, userName }: Props) {
  const timeline = useTimeline(ticketId)
  if (timeline.isPending) return <Skeleton className="h-40" />
  if (timeline.isError) return <LoadError error={timeline.error} retry={() => void timeline.refetch()} />
  return (
    <ol aria-label="History" className="rounded-lg border border-line bg-surface px-4 text-sm">
      {timeline.data.toReversed().map(({ id, type, at, actor, summary, data }) => (
        <li key={id} className="flex flex-wrap gap-x-4 border-b border-line py-3 last:border-0">
          <time dateTime={at} className="w-28 shrink-0 text-muted tabular-nums">
            {formatTime(at)}
          </time>
          <div className="min-w-0 flex-1">
            <p className="font-medium">
              {type === 'ticket.assigned' && typeof data.assignee_id === 'string'
                ? `Assigned to ${userName(data.assignee_id)}`
                : summary}
            </p>
            {typeof data.reason === 'string' && <p className="break-words">{data.reason}</p>}
            <p className="text-xs text-muted">{actor.display_name}</p>
          </div>
        </li>
      ))}
    </ol>
  )
}
