import { http, HttpResponse } from 'msw'
import type { components } from '@/api/generated/platform'

type Notification = components['schemas']['Notification']

const USER = /mock\.(.+)$/
const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString()

const demo = (): Notification[] => [
  {
    id: 'ntf_demo1', user_id: 'usr_anita', type: 'ticket.assigned', title: 'OD-10996 is assigned to you',
    body: 'Airspace closure: guests cannot reach Dubai', link: '/ops/tickets/tkt_10996', data: {}, created_at: ago(4),
    read_at: null,
  },
  {
    id: 'ntf_demo2', user_id: 'usr_anita', type: 'ticket.reply', title: 'OD-11007 has a new reply',
    body: 'Guest name is misspelt', link: '/ops/tickets/tkt_11007', data: {}, created_at: ago(90), read_at: ago(60),
  },
]
let stored = demo()
export const resetNotifications = () => void (stored = demo())

export const handlers = [
  http.get('*/api/v1/notifications', ({ request }) => {
    const user = request.headers.get('Authorization')?.match(USER)?.[1]
    return HttpResponse.json({ items: stored.filter((n) => n.user_id === user), next_cursor: null })
  }),
  http.post('*/api/v1/notifications/:id/read', ({ params }) => {
    stored = stored.map((n) => (n.id === params.id ? { ...n, read_at: n.read_at ?? new Date().toISOString() } : n))
    return HttpResponse.json(stored.find((n) => n.id === params.id))
  }),
]
