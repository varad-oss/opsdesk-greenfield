import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, useSyncExternalStore } from 'react'
import { api } from '@/api/client'
import type { components } from '@/api/generated/supply'
import { getSession, onSessionChange } from '@/api/session'
import { Button, Input, Select, Textarea } from '@/design'

type Recipient = components['schemas']['Recipient']
type Thread = components['schemas']['SideConversation']
type Waiver = components['schemas']['WaiverInput']

export function useSupplyScope() {
  const user = useSyncExternalStore(onSessionChange, getSession)?.principal
  return ['supply', user?.role, user?.user_id, user?.supplier_id]
}

export function useRefreshSupply() {
  const client = useQueryClient()
  const queryKey = useSupplyScope()
  return () => client.invalidateQueries({ queryKey })
}

type Props = { thread: Thread; ticketId?: never; onOpen?: never } |
  { thread?: never; ticketId: string; onOpen: (id: string) => void }

export function StaffActions({ thread, ticketId, onOpen }: Props) {
  const scope = useSupplyScope()
  const refresh = useRefreshSupply()
  const [mode, setMode] = useState<'recipients' | 'waiver' | null>(null)
  const [kind, setKind] = useState<Recipient['kind']>('supplier')
  const [ref, setRef] = useState('')
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [booking, setBooking] = useState('')
  const [reason, setReason] = useState<Waiver['reason_code']>('force_majeure_airspace')
  const [evidence, setEvidence] = useState('')
  const suppliers = useQuery({
    queryKey: [...scope, 'suppliers'], enabled: mode === 'recipients' && kind === 'supplier',
    queryFn: async ({ signal }) => (await api.GET('/api/v1/supply/suppliers', { signal })).data!,
  })
  const save = useMutation({
    mutationFn: async ({ key, remove }: { key: string; remove?: string }) => {
      const header = { 'Idempotency-Key': key }
      if (mode === 'waiver') {
        const result = await api.POST('/api/v1/supply/waivers', { params: { header }, body: {
          ticket_id: thread?.ticket_id ?? ticketId!, side_conversation_id: thread?.id, reason_code: reason,
          booking_ref: booking.trim().toUpperCase(), evidence_document_ids: evidence.split(/[,\s]+/).filter(Boolean),
        } })
        return result.data!.side_conversation_id
      }
      const display_name = kind === 'supplier' ? suppliers.data?.find(s => s.id === ref)?.name ?? ref : ref
      const person = { kind, ref: ref.trim(), display_name }
      if (thread) {
        await api.POST('/api/v1/supply/side-conversations/{id}/participants', {
          params: { path: { id: thread.id } }, body: remove ? { remove: [remove] } : { add: [person] },
        })
        return thread.id
      }
      const result = await api.POST('/api/v1/supply/side-conversations', {
        params: { header }, body: { ticket_id: ticketId, subject, participants: [person],
          first_message: body.trim() ? { body } : null },
      })
      return result.data!.id
    },
    onSuccess: async id => {
      setRef(''); setBody(''); setSubject(''); setEvidence(''); setBooking(''); setMode(null)
      await refresh()
      onOpen?.(id)
    },
  })
  if (!mode) return <div className="flex flex-wrap gap-2">
    <Button size="sm" variant="secondary" onClick={() => { save.reset(); setMode('recipients') }}>
      {thread ? 'Manage recipients' : 'New conversation'}
    </Button>
    <Button size="sm" variant="ghost" onClick={() => { save.reset(); setMode('waiver') }}>Request waiver</Button>
  </div>
  const canSave = mode === 'waiver' ? booking.trim() : ref.trim() && (thread || subject.trim())
  return <form className="space-y-3 rounded-lg bg-sunken p-3 text-sm" onSubmit={e => {
    e.preventDefault()
    if (canSave) save.mutate({ key: crypto.randomUUID() })
  }}>
    {mode === 'waiver' ? <>
      <Input required aria-label="Booking reference" placeholder="Booking reference" value={booking}
        onChange={e => setBooking(e.target.value)} />
      <Select aria-label="Waiver reason" value={reason} onChange={e => setReason(e.target.value as Waiver['reason_code'])}>
        <option value="force_majeure_airspace">Airspace closure</option><option value="flight_cancelled">Flight cancelled</option>
        <option value="medical">Medical</option><option value="bereavement">Bereavement</option><option value="other">Other</option>
      </Select>
      <Input aria-label="Evidence document IDs" value={evidence} placeholder="Evidence document IDs, separated by commas"
        onChange={e => setEvidence(e.target.value)} />
      <p className="text-muted">{thread ? 'The request will be visible to every recipient above.' :
        'A new conversation will be opened with the booked hotel.'}</p>
    </> : <>
      {thread ? thread.participants.map(p => <div className="flex items-center justify-between" key={p.ref}>
        <span>{p.display_name}</span>
        <Button variant="ghost" size="sm" type="button" disabled={thread.participants.length === 1 || save.isPending}
          aria-label={'Remove ' + p.display_name} onClick={() => save.mutate({ key: crypto.randomUUID(), remove: p.ref })}>Remove</Button>
      </div>) : <Input required maxLength={240} aria-label="Subject" placeholder="Conversation subject" value={subject}
        onChange={e => setSubject(e.target.value)} />}
      <Select aria-label="Recipient type" value={kind} onChange={e => {
        setKind(e.target.value as Recipient['kind']); setRef('')
      }}>
        <option value="supplier">Supplier</option><option value="tbo_team">Internal team</option>
        <option value="agency">Ticket agency</option><option value="email">Email contact</option>
      </Select>
      {kind === 'supplier' ? <Select required aria-label="Supplier" value={ref} onChange={e => setRef(e.target.value)}>
        <option value="">Select supplier</option>
        {suppliers.data?.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
      </Select> : <Input required aria-label="Recipient" type={kind === 'email' ? 'email' : 'text'} value={ref}
        placeholder={kind === 'email' ? 'Email address' : kind === 'agency' ? 'Agency ID' : 'Team reference'}
        onChange={e => setRef(e.target.value)} />}
      {suppliers.error && <p role="alert">{suppliers.error.message}</p>}
      {kind === 'email' && <p className="text-muted">This demo records the recipient without sending email.</p>}
      {!thread && <Textarea maxLength={4000} aria-label="First message" placeholder="First message (optional)"
        value={body} onChange={e => setBody(e.target.value)} />}
    </>}
    {save.error && <p role="alert" className="text-danger">{save.error.message}</p>}
    <div className="flex gap-2">
      <Button type="submit" size="sm" disabled={!canSave || save.isPending}>{mode === 'waiver' ? 'Send request' : thread ? 'Add recipient' : 'Open conversation'}</Button>
      <Button type="button" variant="ghost" size="sm" disabled={save.isPending} onClick={() => setMode(null)}>Cancel</Button>
    </div>
  </form>
}
