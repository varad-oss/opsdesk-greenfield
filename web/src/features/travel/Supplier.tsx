import { useMutation, useQuery } from '@tanstack/react-query'
import { ArrowLeft, ChevronRight, Inbox, Send } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link, useParams } from 'react-router'
import { api, ApiError } from '@/api/client'
import type { components } from '@/api/generated/supply'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, Input, labelFor, Select, Skeleton, Textarea } from '@/design'
import { StaffActions, useSupplyScope, useRefreshSupply } from './SupplierActions'

type Thread = components['schemas']['SideConversation']
type Message = components['schemas']['SideMessage']
type Decision = components['schemas']['WaiverDecision']

const format = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

function useInbox() {
  const scope = useSupplyScope()
  return useQuery({
    queryKey: [...scope, 'inbox'], refetchInterval: 15000,
    queryFn: async ({ signal }) => (await api.GET('/api/v1/supplier-portal/inbox', { signal })).data!,
  })
}

function LoadError({ resource, retry }: { resource: string; retry: () => void }) {
  return <div role="alert" className="flex flex-wrap items-center gap-3 p-4 text-sm">
    We couldn't load {resource}.
    <Button type="button" size="sm" variant="secondary" onClick={() => retry()}>Retry</Button>
  </div>
}

function Status({ thread }: { thread: Thread }) {
  const waiting = thread.status === 'awaiting_reply'
  return <Badge tone={waiting ? 'warn' : thread.status === 'answered' ? 'ok' : 'neutral'}>
    {waiting ? 'Awaiting reply' : thread.status === 'answered' ? 'Answered' : thread.status === 'open' ? 'Open' : 'Closed'}
  </Badge>
}

function Recipients({ thread }: { thread: Thread }) {
  return <p className="text-sm text-muted">Recipients · {thread.participants.map(p => p.display_name).join(', ')}</p>
}

export function SupplierInbox() {
  const { data, isPending, error, refetch } = useInbox()
  const [filter, setFilter] = useState('all')
  const [search, setSearch] = useState('')
  const shown = data?.filter(t => (filter === 'all' || t.status === filter) &&
    [t.subject, ...t.participants.map(p => p.display_name)].join(' ').toLowerCase().includes(search.trim().toLowerCase()))
  return <div className="max-w-[75rem] space-y-5">
    <div className="flex items-center gap-3">
      <span className="rounded-lg bg-accent-soft p-3 text-accent-strong"><Inbox size={22} /></span>
      <div><h1 className="text-xl font-[650] tracking-tight sm:text-2xl">Supplier inbox</h1>
        <p className="text-sm text-muted">{data ? data.filter(t => t.status === 'awaiting_reply').length + ' awaiting your reply' : 'Reservation requests'}</p>
      </div>
    </div>
    <div className="flex flex-wrap gap-2">
      <Input type="search" value={search} aria-label="Search conversations" className="min-w-44 flex-1"
        placeholder="Search by subject or recipient" onChange={e => setSearch(e.target.value)} />
      <Select aria-label="Filter conversations" value={filter} className="w-48" onChange={e => setFilter(e.target.value)}>
        <option value="all">All conversations</option><option value="awaiting_reply">Awaiting reply</option>
        <option value="answered">Answered</option><option value="open">Open</option><option value="closed">Closed</option>
      </Select>
    </div>
    <Card className="divide-y divide-line overflow-hidden">
      {isPending ? <Skeleton className="h-36" /> : error ? <LoadError resource="your inbox" retry={refetch} /> :
        shown?.length ? shown.map(thread => (
          <Link key={thread.id} to={'/supplier/threads/' + thread.id} className="flex items-center gap-3 p-5 hover:bg-sunken">
            <div className="min-w-0 flex-1 space-y-1">
              <div className="flex flex-wrap items-center gap-2"><strong className="break-words">{thread.subject}</strong>
                <Status thread={thread} /></div>
              <Recipients thread={thread} />
            </div>
            <span className="text-xs text-muted">{format.format(new Date(thread.last_message_at ?? thread.created_at))}</span>
            <ChevronRight size={16} className="text-muted" />
          </Link>
        )) : <p className="p-8 text-center text-muted">{data?.length ? 'No matching conversations' : 'Your inbox is empty'}</p>}
    </Card>
  </div>
}

function DecisionForm({ id }: { id: string }) {
  const refresh = useRefreshSupply()
  const [outcome, setOutcome] = useState<Decision['outcome'] | ''>('')
  const [note, setNote] = useState('')
  const [conditions, setConditions] = useState('')
  const save = useMutation({
    mutationFn: async (body: Decision) => (await api.POST('/api/v1/supplier-portal/waivers/{waiver_id}/decision',
      { params: { path: { waiver_id: id } }, body })).data!,
    onSuccess: async () => { setNote(''); setConditions(''); setOutcome(''); await refresh() },
  })
  if (save.data && save.data.state !== 'info_requested') return <span role="status">Decision recorded</span>
  return <form className="mt-3 space-y-2 rounded-lg border border-line bg-surface p-3" onSubmit={e => {
    e.preventDefault()
    if (outcome) save.mutate({ outcome, note, conditions: outcome === 'approved' ? conditions.trim() || null : null })
  }}>
    <label className="block text-sm font-medium">Waiver decision
      <Select className="mt-1" required value={outcome} onChange={e => setOutcome(e.target.value as Decision['outcome'])}>
        <option value="">Choose a decision</option><option value="approved">Approve waiver</option>
        <option value="declined">Decline waiver</option><option value="info_requested">Request information</option>
      </Select>
    </label>
    {outcome === 'approved' && <Input aria-label="Waiver conditions" placeholder="Conditions (optional)" maxLength={4000}
      value={conditions} onChange={e => setConditions(e.target.value)} />}
    <Textarea aria-label="Decision note" className="min-h-16" required placeholder="Explain your decision" maxLength={4000}
      value={note} onChange={e => setNote(e.target.value)} />
    {save.error && <p role="alert">{save.error instanceof ApiError ? save.error.problem.detail :
      "We couldn't confirm your decision. Check the conversation before trying again."}</p>}
    <Button type="submit" size="sm" disabled={!outcome || !note.trim() || save.isPending}>Record decision</Button>
  </form>
}

function MessageBody({ item, messages, supplier }: { item: Message; messages: Message[]; supplier: boolean }) {
  const part = item.structured
  const id = part?.details?.waiver_id
  const waiver = part && 'kind' in part && part.kind === 'waiver_request' && typeof id === 'string'
  const complete = waiver && messages.some(m => m.structured && 'outcome' in m.structured &&
    m.structured.details?.waiver_id === id && ['approved','declined'].includes(m.structured.outcome))
  return <li className="space-y-2 border-b border-line py-4">
    <div className="flex flex-wrap items-center gap-2">
      <strong className="text-sm">{item.author.display_name}</strong>
      {part && <Badge tone="info">{labelFor('kind' in part ? part.kind : part.outcome)}</Badge>}
      <time className="ml-auto text-xs text-muted" dateTime={item.at}>{format.format(new Date(item.at))}</time>
    </div>
    <p className="whitespace-pre-wrap break-words text-sm">{item.body}</p>
    {part && 'kind' in part && <p className="text-sm text-muted">
      {part.booking_ref}{typeof part.details?.reason_code === 'string' && ' · ' + labelFor(part.details.reason_code)}
      {typeof part.details?.evidence_count === 'number' && ' · Evidence files · ' + part.details.evidence_count}
    </p>}
    {part && 'reference' in part && part.reference && <p className="font-mono text-sm">{part.reference}</p>}
    {typeof part?.details?.conditions === 'string' && <p className="text-sm">Conditions · {part.details.conditions}</p>}
    {!supplier && typeof id === 'string' && part && 'outcome' in part && part.outcome === 'approved' &&
      <p className="text-sm">Approved waiver ID <code className="select-all">{id}</code></p>}
    {supplier && waiver && !complete && <DecisionForm id={id} />}
  </li>
}

function Conversation({ thread, supplier = false }: { thread: Thread; supplier?: boolean }) {
  const scope = useSupplyScope()
  const refresh = useRefreshSupply()
  const [body, setBody] = useState('')
  const [outcome, setOutcome] = useState('')
  // A response can be lost after the server has already saved the reply.
  const replyKey = useRef<string | null>(null)
  const path = { id: thread.id }
  const { data, isPending, error, refetch } = useQuery({
    queryKey: [...scope, 'thread', thread.id], refetchInterval: 15000,
    queryFn: async ({ signal }) => (await api.GET('/api/v1/supply/side-conversations/{id}/messages', { params: { path }, signal })).data!,
  })
  const reply = useMutation({
    mutationFn: async (key: string) => api.POST('/api/v1/supply/side-conversations/{id}/messages', {
      params: { path, header: { 'Idempotency-Key': key } },
      body: { body, structured: outcome ? { outcome: outcome as components['schemas']['SupplierAnswer']['outcome'] } : null },
    }),
    onSuccess: async () => { replyKey.current = null; setBody(''); setOutcome(''); await refresh() },
  })
  if (isPending) return <Skeleton className="h-32" />
  if (error) return <LoadError resource="the messages" retry={refetch} />
  return <div className="space-y-3">
    <Recipients thread={thread} />
    {!supplier && <StaffActions thread={thread} />}
    <ol>{data?.map(m => <MessageBody key={m.id} item={m} messages={data} supplier={supplier && thread.status !== 'closed'} />)}</ol>
    {thread.status !== 'closed' && <form className="space-y-2" onSubmit={e => {
      e.preventDefault()
      replyKey.current ??= crypto.randomUUID()
      reply.mutate(replyKey.current)
    }}>
      {supplier && <label className="block text-sm font-medium">What is your answer?
        <Select aria-label="Reply type" className="mt-1" value={outcome} disabled={reply.isPending}
          onChange={e => { replyKey.current = null; setOutcome(e.target.value) }}>
        <option value="">Just a message</option><option value="confirmed">Reservation confirmed</option>
        <option value="alternative_offered">Alternative offered</option><option value="need_info">More information needed</option>
      </Select></label>}
      <Textarea aria-label="Reply" required maxLength={4000} value={body} placeholder="Reply to the listed recipients"
        disabled={reply.isPending} onChange={e => { replyKey.current = null; setBody(e.target.value) }} />
      {reply.error && <p role="alert" className="text-sm text-danger">{reply.error instanceof ApiError ? reply.error.problem.detail :
        "We couldn't confirm delivery. Try sending your reply again."}</p>}
      <Button type="submit" disabled={!body.trim() || reply.isPending}><Send />Send reply</Button>
    </form>}
  </div>
}

export function SupplierThread() {
  const { sideConversationId } = useParams()
  const { data, error, isPending, refetch } = useInbox()
  const thread = data?.find(t => t.id === sideConversationId)
  return <div className="max-w-[47.5rem] space-y-4">
    <Link className="inline-flex items-center gap-2 text-sm text-accent-strong" to="/supplier/inbox"><ArrowLeft size={16} />Inbox</Link>
    {isPending ? <Skeleton className="h-40" /> : error ? <LoadError resource="the conversation" retry={refetch} /> :
      !thread ? <p role="alert">Conversation unavailable.</p> :
      <Card><CardHeader><h1 className="text-xl font-[650] tracking-tight sm:text-2xl">{thread.subject}</h1><Status thread={thread} /></CardHeader>
        <CardContent><Conversation key={thread.id} thread={thread} supplier /></CardContent></Card>}
  </div>
}

export function SideConversationsPanel({ ticketId }: { ticketId: string }) {
  const scope = useSupplyScope()
  const [current, setCurrent] = useState('')
  const { data, error, isPending, refetch } = useQuery({
    queryKey: [...scope, 'ticket', ticketId], refetchInterval: 20000,
    queryFn: async ({ signal }) => (await api.GET('/api/v1/supply/side-conversations',
      { params: { query: { ticket_id: ticketId } }, signal })).data!,
  })
  const active = data?.find(t => t.id === current)
  return <Card><CardHeader><CardTitle>Side conversations</CardTitle></CardHeader>
    <CardContent className="space-y-3">
      {isPending ? <Skeleton className="h-12" /> : error ? <LoadError resource="side conversations" retry={refetch} /> :
        data?.length ? data.map(t => <button key={t.id} aria-expanded={t === active}
          onClick={() => setCurrent(t === active ? '' : t.id)}
          className="flex w-full items-center gap-2 rounded-md border border-line p-3 text-left text-sm hover:bg-sunken">
          <span className="flex-1 font-medium">{t.subject}</span><Status thread={t} />
          <ChevronRight size={16} className={t === active ? 'rotate-90' : ''} />
        </button>) : <p className="text-sm text-muted">No conversations yet.</p>}
      {active && <Conversation thread={active} key={active.id} />}
      <StaffActions key={ticketId} ticketId={ticketId} onOpen={setCurrent} />
    </CardContent>
  </Card>
}
