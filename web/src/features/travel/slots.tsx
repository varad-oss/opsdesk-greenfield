import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FileText, Paperclip } from 'lucide-react'
import { useState, useSyncExternalStore } from 'react'
import { api } from '@/api/client'
import type { components } from '@/api/generated/documents'
import { getSession, onSessionChange } from '@/api/session'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, FileDrop, Skeleton } from '@/design'

type Analysis = components['schemas']['DocumentAnalysis']
type Slot = { ticketId?: string; sessionId?: string }
const label = (value: string) => value.replaceAll('_', ' ')
const percent = (value: number) => Math.round(value * 100) + '%'

export function DocumentAnalysisView({ analysis }: { analysis: Analysis }) {
  return <section aria-label="Document analysis" className="space-y-3 break-words text-sm">
    <div className="flex flex-wrap items-center gap-2">
      <h3 className="font-semibold capitalize">{label(analysis.doc_type)}</h3>
      <Badge tone="accent">{percent(analysis.doc_type_confidence)}</Badge>
      <span className="text-xs text-muted">{label(analysis.extraction_method)}</span>
    </div>
    {analysis.suspected_instructions && <p role="alert" className="rounded-md bg-danger-soft p-2 text-danger">
      Possible instructions in the attachment. Review manually before relying on this evidence.
    </p>}
    <p className="text-muted">{analysis.relevance.reason}</p>
    {analysis.discrepancies.length > 0 && <div className="rounded-md bg-sunken p-3">
      <h4 className="font-semibold">Discrepancies</h4>
      <ul className="space-y-1">{analysis.discrepancies.map((item, i) => <li key={i}>{item}</li>)}</ul>
    </div>}
    <dl className="divide-y divide-line">
      {Object.entries(analysis.fields).map(([name, field]) => <div key={name} className="py-2">
        <dt className="flex flex-wrap items-baseline justify-between gap-1 capitalize text-muted">
          {label(name)}<span className="text-xs">{field.page && 'p. ' + field.page + ' · '}{percent(field.confidence)}</span>
        </dt>
        <dd>{field.value ?? 'Unknown'} {field.masked && <Badge>Masked</Badge>}</dd>
      </div>)}
    </dl>
    <h4 className="font-semibold">Evidence checks</h4>
    {analysis.checks.map(check => <div key={check.check} className="space-y-1 border-l-2 border-line pl-2">
      <div className="flex flex-wrap items-center justify-between gap-2 capitalize">
        {label(check.check)}
        <Badge tone={check.status === 'pass' ? 'ok' : check.status === 'fail' ? 'danger' :
          check.status === 'warn' ? 'warn' : 'neutral'}>{check.status}</Badge>
      </div>
      <p>Expected · {check.expected ?? 'Unknown'}</p>
      <p>Found · {check.found ?? 'Unknown'}</p>
      <p className="text-xs text-muted">{check.source.label} · {check.source.ref}</p>
    </div>)}
    {analysis.authenticity_signals.length > 0 && <>
      <h4 className="font-semibold">Review signals</h4>
      {analysis.authenticity_signals.map(signal => <p key={signal.signal}
        className={signal.severity === 'warn' ? 'text-warning' : 'text-muted'}>{signal.detail}</p>)}
    </>}
  </section>
}

async function attachments({ ticketId, sessionId }: Slot, signal: AbortSignal) {
  const ids = new Set<string>()
  let booking: string | undefined
  if (ticketId) {
    const path = { ticket_id: ticketId }
    const ticket = (await api.GET('/api/v1/tickets/{ticket_id}', { params: { path }, signal })).data!
    booking = ticket.booking_ref ?? undefined
    let cursor: string | null | undefined
    do {
      const page = (await api.GET('/api/v1/tickets/{ticket_id}/messages', {
        params: { path, query: { cursor, limit: 50 } }, signal,
      })).data!
      for (const message of page.items) {
        for (const id of message.attachment_document_ids ?? []) ids.add(id)
      }
      cursor = page.next_cursor
    } while (cursor)
  } else if (sessionId) {
    const session = (await api.GET('/api/v1/assist/sessions/{session_id}', {
      params: { path: { session_id: sessionId } }, signal,
    })).data!
    for (const document of session.documents ?? []) ids.add(document.id)
    for (const message of session.messages ?? []) {
      for (const id of message.attachment_document_ids ?? []) ids.add(id)
    }
  }
  return { ids: [...ids], booking }
}

function Evidence({ id, scope, booking }: { id: string; scope: string; booking?: string }) {
  const client = useQueryClient()
  const path = { document_id: id }
  const key = ['documents', scope, id]
  const details = useQuery({
    queryKey: key, retry: false,
    queryFn: async ({ signal }) => (await api.GET('/api/v1/documents/{document_id}', { params: { path }, signal })).data!,
  })
  const cached = useQuery({
    queryKey: [...key, 'analysis'], enabled: details.data?.status === 'analyzed', retry: false,
    queryFn: async ({ signal }) => (await api.GET('/api/v1/documents/{document_id}/analysis', {
      params: { path }, signal,
    })).data!,
  })
  const analyze = useMutation({
    retry: false, networkMode: 'always',
    mutationFn: async () => (await api.POST('/api/v1/documents/{document_id}/analyze', {
      params: { path }, body: { booking_ref: booking },
    })).data!,
    onSuccess: async data => {
      client.setQueryData([...key, 'analysis'], data)
      await client.invalidateQueries({ queryKey: key, exact: true })
    },
  })
  const download = useMutation({
    mutationFn: async () => {
      const data = (await api.GET('/api/v1/documents/{document_id}/content', {
        params: { path }, parseAs: 'blob',
      })).data!
      const url = URL.createObjectURL(data)
      const link = document.createElement('a')
      link.href = url
      link.download = details.data!.filename
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    },
  })
  if (details.error) return <p role="alert">{details.error.message}</p>
  if (details.isPending) return <Skeleton className="h-16" />
  const analysis = cached.data
  const failure = analyze.error ?? download.error ?? cached.error
  return <article className="space-y-3 border-t border-line pt-3 text-sm">
    <div className="flex items-start gap-2">
      <FileText className="size-4 shrink-0" aria-hidden />
      <div className="min-w-0">
        <p className="break-all font-medium">{details.data.filename}</p>
        <p className="select-all break-all font-mono text-xs text-muted">{id}</p>
      </div>
    </div>
    <div className="flex flex-wrap gap-2">
      <Button size="sm" disabled={analyze.isPending} onClick={() => analyze.mutate()}>
        {analyze.isPending ? 'Analyzing…' : analysis ? 'Check again' : 'Analyze document'}
      </Button>
      <Button size="sm" variant="secondary" disabled={download.isPending} onClick={() => download.mutate()}>Download</Button>
    </div>
    {failure && <p role="alert">{failure.message}</p>}
    {analysis && <DocumentAnalysisView analysis={analysis} />}
  </article>
}

function Attachments({ slot, scope }: { slot: Slot; scope: string }) {
  const client = useQueryClient()
  const { ticketId } = slot
  const [file, setFile] = useState<File>()
  const [version, setVersion] = useState(0)
  const list = useQuery({
    queryKey: ['ops', 'documents', scope],
    queryFn: ({ signal }) => attachments(slot, signal),
    retry: false,
  })
  const upload = useMutation({
    retry: false, networkMode: 'always',
    mutationFn: async (attachment: File) => {
      const form = new FormData()
      form.append('file', attachment)
      return (await api.POST('/api/v1/documents', {
        params: { query: { ticket_id: ticketId } },
        body: { file: attachment.name }, bodySerializer: () => form,
      })).data!
    },
    onSuccess: async doc => {
      setVersion(v => v + 1)
      setFile(undefined)
      client.setQueryData(['documents', scope, doc.id], doc)
      await client.invalidateQueries({ queryKey: ['ops'] })
    },
  })
  const tooLarge = !!file && file.size > 10 * 1024 * 1024
  if (list.error) return <p role="alert">{list.error.message}</p>
  if (list.isPending) return <Skeleton className="h-16" />
  return <>
    {ticketId && <div className="space-y-2">
      <FileDrop key={version} label="Choose evidence" hint="PDF, PNG or JPEG, up to 10 MB"
        accept="application/pdf,image/png,image/jpeg" disabled={upload.isPending} file={file ?? null}
        onFile={chosen => { upload.reset(); setFile(chosen ?? undefined) }} />
      {tooLarge && <p role="alert" className="text-sm text-danger">Choose a file up to 10 MB.</p>}
      {upload.error && <p role="alert" className="text-sm text-danger">{upload.error.message}</p>}
      <Button size="sm" variant="secondary" disabled={!file || tooLarge || upload.isPending}
        onClick={() => file && upload.mutate(file)}><Paperclip aria-hidden />Attach to ticket</Button>
      <p className="text-xs text-muted">Adds an attachment to the ticket history.</p>
    </div>}
    {list.data.ids.length === 0 && <p className="text-muted">No documents attached.</p>}
    {list.data.ids.map(id => <Evidence key={id} id={id} scope={scope} booking={list.data.booking} />)}
  </>
}

export function DocumentList(slot: Slot) {
  const principal = useSyncExternalStore(onSessionChange, getSession)?.principal
  const scope = [principal?.role, principal?.user_id, principal?.agency_id, slot.ticketId, slot.sessionId].join('/')
  return <Card>
    <CardHeader><CardTitle>Documents</CardTitle></CardHeader>
    <CardContent className="space-y-4">
      {principal && (slot.ticketId || slot.sessionId) && <Attachments key={scope} slot={slot} scope={scope} />}
    </CardContent>
  </Card>
}
