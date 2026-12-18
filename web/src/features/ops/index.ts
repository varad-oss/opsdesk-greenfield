import { createElement } from 'react'
import { type AppRoute, STAFF } from '@/app/routes'
import { QueuePage } from './QueuePage'
import { TicketPage } from './TicketPage'

export const routes: AppRoute[] = [
  {
    path: '/ops/triage',
    element: createElement(QueuePage, { key: 'triage', view: 'triage' }),
    roles: STAFF,
    nav: { label: 'Triage', section: 'ops', order: 10 },
  },
  {
    path: '/ops/mine',
    element: createElement(QueuePage, { key: 'mine', view: 'mine' }),
    roles: STAFF,
    nav: { label: 'My queue', section: 'ops', order: 20 },
  },
  { path: '/ops/tickets/:ticketId', element: createElement(TicketPage), roles: STAFF },
]
