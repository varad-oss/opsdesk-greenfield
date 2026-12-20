import { useQuery } from '@tanstack/react-query'
import { BookOpen, Search } from 'lucide-react'
import { useState, useSyncExternalStore } from 'react'
import { api } from '@/api/client'
import { getSession, onSessionChange } from '@/api/session'
import { STAFF } from '@/app/routes'
import { Badge, Button, Input, Skeleton } from '@/design'

export function PolicyLookup() {
  const user = useSyncExternalStore(onSessionChange, getSession)?.principal
  if (!user || !STAFF.includes(user.role)) return null
  const scope = JSON.stringify([user.role, user.user_id, user.agency_id])
  return <Lookup key={scope} scope={scope} />
}

function Lookup({ scope }: { scope: string }) {
  const [request, setRequest] = useState<{ q: string; effective_at?: string }>()
  const { data, error, isPending, refetch } = useQuery({
    queryKey: ['travel', scope, 'knowledge', request],
    enabled: !!request,
    queryFn: async ({ signal }) => {
      if (!request) return []
      return (await api.GET('/api/v1/knowledge/search', { params: { query: request }, signal })).data
    },
  })
  return <details className="group border-t border-line pt-3 text-sm">
    <summary className="cursor-pointer font-semibold text-accent">
      <BookOpen aria-hidden className="mr-2 inline size-4" />Look up policy
    </summary>
    <form className="mt-3 space-y-3" role="search" aria-label="Policy lookup" onSubmit={event => {
      event.preventDefault()
      const fields = new FormData(event.currentTarget)
      const q = String(fields.get('q') ?? '').trim()
      const effective_at = String(fields.get('effective_at') ?? '') || undefined
      if (!q) return
      if (request?.q === q && request.effective_at === effective_at) void refetch()
      else setRequest({ q, effective_at })
    }}>
      <Input name="q" type="search" aria-label="Policy keywords" required maxLength={500}
        pattern=".*\S.*" placeholder="Airspace closure waiver" />
      <div className="flex flex-wrap items-end gap-2">
        <label className="min-w-0 flex-1 text-xs text-muted">Effective on (defaults to today)
          <Input name="effective_at" type="date" className="mt-1" />
        </label>
        <Button type="submit" variant="secondary"><Search aria-hidden />Search policies</Button>
      </div>
    </form>
    {request && <div aria-live="polite" className="mt-3 space-y-3">
      {isPending ? <Skeleton className="h-16" /> : error ? <p role="alert">{error.message}</p> :
        !data?.length ? <p>No policies found for “{request.q}”. Try a different phrase or date.</p> :
        <ol className="divide-y divide-line">
          {data.map(hit => <li key={hit.chunk_id} className="space-y-2 py-3">
            <div className="flex flex-wrap items-center gap-2">
              <h4 className="font-semibold">{hit.title}</h4><Badge tone="neutral">{hit.version}</Badge>
            </div>
            <p className="break-words font-mono text-xs text-muted">{hit.section}</p>
            <p className="whitespace-pre-line">{hit.text}</p>
            <p className="text-xs text-muted">{hit.source.label}</p>
          </li>)}
        </ol>}
    </div>}
  </details>
}
