import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { getSession } from '@/api/session'
import { Button, Card, cn, EmptyState, Skeleton, StatusPill, Table, TableCell, TableHead, TableRow } from '@/design'
import { type Theme, useNames, useRecomputeThemes, useThemes, useThemeTickets } from './api'
import { formatTime } from './format'
import { LoadError } from './parts'
import { ProductLink } from './ProductLink'

const TREND = { up: 'Up on last week', flat: 'Same as last week', down: 'Down on last week' }
const tickets = (count: number) => `${count} ${count === 1 ? 'ticket' : 'tickets'}`

/** What agencies write about this week, and the tickets behind each theme. */
export function InsightsPage() {
  const themes = useThemes()
  const [params, setParams] = useSearchParams()
  const role = getSession()?.principal.role
  const chosen = themes.data?.find((theme) => theme.id === params.get('theme')) ?? themes.data?.[0]

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Insights</h1>
          <p className="text-sm text-muted">What tickets were about in the last seven days.</p>
        </div>
        {(role === 'ops_lead' || role === 'admin') && <UpdateThemes updatedAt={themes.dataUpdatedAt} />}
      </div>
      {themes.isError && <LoadError error={themes.error} retry={() => void themes.refetch()} />}
      {themes.isPending && <Skeleton className="h-64" />}
      {themes.data?.length === 0 && (
        <EmptyState title="No themes this week">Tickets are sorted into themes every 15 minutes.</EmptyState>
      )}
      {themes.data && chosen && (
        <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[20rem_minmax(0,1fr)]">
          <Card>
            <ul aria-label="Themes this week">
              {themes.data.map((theme) => (
                <li key={theme.id} className="border-b border-line last:border-0">
                  <ThemeButton
                    theme={theme}
                    most={themes.data[0]!.ticket_count_7d}
                    selected={theme.id === chosen.id}
                    onSelect={() => setParams({ theme: theme.id }, { replace: true })}
                  />
                </li>
              ))}
            </ul>
          </Card>
          <ThemeDetail key={chosen.id} theme={chosen} canLink={role === 'ops_lead'} />
        </div>
      )}
    </div>
  )
}

/** Waits for the list to be read again, which happens when the job announces that it is done. */
function UpdateThemes({ updatedAt }: { updatedAt: number }) {
  const recompute = useRecomputeThemes()
  const [startedAt, setStartedAt] = useState(0)
  const waiting = recompute.isPending || (recompute.isSuccess && updatedAt <= startedAt)
  return (
    <div className="flex items-center gap-3">
      {recompute.error && (
        <p role="alert" className="text-sm text-danger">
          {recompute.error.message}
        </p>
      )}
      <Button
        variant="secondary"
        size="sm"
        disabled={waiting}
        onClick={() => {
          setStartedAt(Date.now())
          recompute.mutate()
        }}
      >
        {waiting ? 'Updating themes' : 'Update themes'}
      </Button>
    </div>
  )
}

type ThemeButtonProps = { theme: Theme; most: number; selected: boolean; onSelect: () => void }

function ThemeButton({ theme, most, selected, onSelect }: ThemeButtonProps) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onSelect}
      className={cn('w-full space-y-1.5 px-4 py-3 text-left hover:bg-sunken', selected && 'bg-sunken')}
    >
      <span className="flex items-baseline justify-between gap-3">
        <span className={cn('inline-block text-sm first-letter:uppercase', selected && 'font-semibold')}>
          {theme.label}
        </span>
        <span className="shrink-0 text-sm tabular-nums">{tickets(theme.ticket_count_7d)}</span>
      </span>
      <span aria-hidden className="block h-1.5 rounded-full bg-line">
        <span
          className="block h-full rounded-full bg-accent"
          style={{ width: `${(theme.ticket_count_7d / most) * 100}%` }}
        />
      </span>
      <span className="block text-xs text-muted">{TREND[theme.trend]}</span>
    </button>
  )
}

function ThemeDetail({ theme, canLink }: { theme: Theme; canLink: boolean }) {
  const found = useThemeTickets(theme.id)
  const names = useNames()
  const items = found.data?.pages.flatMap((page) => page.items)

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line p-4">
        <div>
          <h2 className="font-semibold first-letter:uppercase">{theme.label}</h2>
          {theme.description && <p className="text-sm text-muted">{theme.description}</p>}
        </div>
        <ProductLink theme={theme} canLink={canLink} />
      </div>
      {found.isError && <LoadError error={found.error} retry={() => void found.refetch()} />}
      {found.isPending && <Skeleton className="m-4 h-32" />}
      {items && (
        <Table aria-label="Tickets in this theme">
          <thead>
            <tr>
              {['Ticket', 'Agency', 'Status', 'Raised'].map((column) => (
                <TableHead key={column}>{column}</TableHead>
              ))}
            </tr>
          </thead>
          <tbody>
            {items.map((ticket) => (
              <TableRow key={ticket.id}>
                <TableCell className="min-w-56">
                  <Link to={`/ops/tickets/${ticket.id}`} className="font-medium hover:text-accent hover:underline">
                    {ticket.title}
                  </Link>
                  <p className="text-xs text-muted tabular-nums">{ticket.ticket_number}</p>
                </TableCell>
                <TableCell>{names.agency(ticket.agency_id)}</TableCell>
                <TableCell>
                  <StatusPill status={ticket.status} />
                </TableCell>
                <TableCell className="whitespace-nowrap tabular-nums">{formatTime(ticket.created_at)}</TableCell>
              </TableRow>
            ))}
          </tbody>
        </Table>
      )}
      {found.hasNextPage && (
        <div className="border-t border-line p-3 text-center">
          <Button
            variant="secondary"
            size="sm"
            disabled={found.isFetchingNextPage}
            onClick={() => void found.fetchNextPage()}
          >
            Show more tickets
          </Button>
        </div>
      )}
    </Card>
  )
}
