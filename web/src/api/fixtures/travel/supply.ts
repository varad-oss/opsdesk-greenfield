import { http, HttpResponse } from 'msw'
import type { components } from '@/api/generated/supply'
import { getSession, type Session } from '@/api/session'

type Thread = components['schemas']['SideConversation']
type Message = components['schemas']['SideMessage']
type Inbox = { thread: Thread; messages: Message[] }

// Mirror the two flagship conversations. Replies live only for this demo sign-in.
const inboxes = new WeakMap<Session, Inbox>()

function inbox() {
  const session = getSession()
  if (!session || session.principal.role !== 'supplier') return
  const supplier = session.principal.supplier_id
  if (supplier !== 'sup_azure_creek' && supplier !== 'sup_lotus_bay') return
  const existing = inboxes.get(session)
  if (existing) return existing

  const dubai = supplier === 'sup_azure_creek'
  const at = new Date(Date.now() - (dubai ? 150 : 8 * 24 * 60) * 60_000).toISOString()
  const author: Message['author'] = dubai ? { type: 'user', id: 'usr_omar', display_name: 'Omar' } :
    { type: 'user', id: 'usr_mei', display_name: 'Mei' }
  const thread: Thread = {
    id: dubai ? 'sdc_10996' : 'sdc_10988',
    ticket_id: dubai ? 'tkt_10996' : 'tkt_10988',
    subject: dubai ? 'Dubai overbooking · room needed tonight' : 'Refund release · RF-77120',
    status: dubai ? 'awaiting_reply' : 'answered',
    participants: [{ kind: 'supplier', ref: supplier, display_name: session.principal.display_name, added_at: at }],
    created_by: author, created_at: at, last_message_at: at,
  }
  const messages: Message[] = [{
    id: 'sdm_request', side_conversation_id: thread.id, at, author,
    body: dubai ? 'Please confirm if a room or a nearby alternative is available for tonight.' :
      'Please confirm the refund release date for the cancelled stay.',
  }]
  if (!dubai) messages.push({
    id: 'sdm_refund', side_conversation_id: thread.id, at,
    author: { type: 'supplier', id: supplier, display_name: session.principal.display_name },
    body: 'The refund is awaiting release by our accounts team.',
  })
  const result = { thread, messages }
  inboxes.set(session, result)
  return result
}

const messagesPath = '*/api/v1/supply/side-conversations/:id/messages'
const unavailable = () => HttpResponse.json({ detail: 'Conversation unavailable.' }, { status: 404 })

// The hotel's own stays, mirroring the flagship seed: the Raos at Azure Creek, the Kapoors' cancelled Phuket stay.
function stays() {
  const supplier = getSession()?.principal.supplier_id
  const day = (offset: number) => new Date(Date.now() + offset * 86_400_000).toISOString().slice(0, 10)
  const base = { room_type: 'Deluxe', board: 'Breakfast included' }
  if (supplier === 'sup_azure_creek')
    return [{ ...base, booking_ref: 'TBOH-418230', item_id: 'bki_418230_1', status: 'confirmed', hotel: 'Azure Creek Hotel',
      city: 'Dubai', check_in: day(2), check_out: day(5), nights: 3, lead_guest: 'Anil Rao', guests: ['Anil Rao', 'Meera Rao'] }]
  if (supplier === 'sup_lotus_bay')
    return [{ ...base, booking_ref: 'TBOH-415907', item_id: 'bki_415907_1', status: 'cancelled', hotel: 'Lotus Bay Resort',
      city: 'Phuket', check_in: day(-9), check_out: day(-5), nights: 4, lead_guest: 'Neel Kapoor',
      guests: ['Neel Kapoor', 'Reva Kapoor', 'Dev Kapoor', 'Pari Kapoor'] }]
  return []
}

export const supplierHandlers = [
  http.get('*/api/v1/supplier-portal/stays', () => HttpResponse.json(stays())),
  http.get('*/api/v1/supplier-portal/inbox', () => {
    const data = inbox()
    return HttpResponse.json(data ? [data.thread] : [])
  }),
  http.get(messagesPath, ({ params }) => {
    const data = inbox()
    if (!data || data.thread.id !== params.id) return unavailable()
    return HttpResponse.json(data.messages)
  }),
  http.post(messagesPath, async ({ params, request }) => {
    const input = await request.json() as components['schemas']['SideMessageInput']
    const data = inbox()
    if (!data || data.thread.id !== params.id) return unavailable()
    const key = request.headers.get('Idempotency-Key')
    if (!key || !input.body?.trim() || (input.structured && !('outcome' in input.structured))) {
      return HttpResponse.json({ detail: 'Check the reply and try again.' }, { status: 422 })
    }
    const id = 'sdm_' + key
    const existing = data.messages.find(message => message.id === id)
    if (existing) return HttpResponse.json(existing)
    const recipient = data.thread.participants[0]
    const message: Message = {
      id, side_conversation_id: data.thread.id, at: new Date().toISOString(),
      author: { type: 'supplier', id: recipient.ref, display_name: recipient.display_name },
      body: input.body, structured: input.structured,
    }
    data.messages.push(message)
    data.thread.status = 'answered'
    data.thread.last_message_at = message.at
    return HttpResponse.json(message, { status: 201 })
  }),
]
