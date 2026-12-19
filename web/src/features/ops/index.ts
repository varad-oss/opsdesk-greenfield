import { createElement } from 'react'
import { type AppRoute, STAFF } from '@/app/routes'
import { AgencyTicketPage } from './AgencyTicketPage'
import { AgencyTicketsPage } from './AgencyTicketsPage'
import { BrowsePage } from './BrowsePage'
import { QueuePage } from './QueuePage'
import { TicketPage } from './TicketPage'

export const routes: AppRoute[] = [
  {
    path: '/agency/tickets',
    element: createElement(AgencyTicketsPage),
    roles: ['agency_user'],
    nav: { label: 'Tickets', section: 'agency', order: 10 },
  },
  { path: '/agency/tickets/:ticketId', element: createElement(AgencyTicketPage), roles: ['agency_user'] },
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
  {
    path: '/ops/at-risk',
    element: createElement(QueuePage, { key: 'at_risk', view: 'at_risk' }),
    roles: STAFF,
    nav: { label: 'At risk', section: 'ops', order: 25 },
  },
  {
    path: '/ops/browse',
    element: createElement(BrowsePage),
    roles: STAFF,
    nav: { label: 'Browse', section: 'ops', order: 30 },
  },
  { path: '/ops/tickets/:ticketId', element: createElement(TicketPage), roles: STAFF },
]
