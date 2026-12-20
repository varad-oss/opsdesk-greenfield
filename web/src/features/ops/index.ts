import { createElement } from 'react'
import { type AppRoute, STAFF } from '@/app/routes'
import { AgencyTicketPage } from './AgencyTicketPage'
import { AgencyTicketsPage } from './AgencyTicketsPage'
import { ESCALATION_DESK } from './api'
import { BrowsePage } from './BrowsePage'
import { EscalationsPage } from './EscalationsPage'
import { ExportsPage } from './ExportsPage'
import { InsightsPage } from './InsightsPage'
import { OverviewPage } from './OverviewPage'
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
    path: '/ops/overview',
    element: createElement(OverviewPage),
    roles: ESCALATION_DESK,
    nav: { label: 'Overview', section: 'ops', order: 5 },
  },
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
    path: '/ops/escalations',
    element: createElement(EscalationsPage),
    roles: ESCALATION_DESK,
    nav: { label: 'Escalations', section: 'ops', order: 27 },
  },
  {
    path: '/ops/insights',
    element: createElement(InsightsPage),
    roles: ESCALATION_DESK,
    nav: { label: 'Insights', section: 'ops', order: 40 },
  },
  {
    path: '/ops/exports',
    element: createElement(ExportsPage),
    roles: STAFF,
    nav: { label: 'Exports', section: 'ops', order: 45 },
  },
  {
    path: '/ops/browse',
    element: createElement(BrowsePage),
    roles: STAFF,
    nav: { label: 'Browse', section: 'ops', order: 30 },
  },
  { path: '/ops/tickets/:ticketId', element: createElement(TicketPage), roles: STAFF },
]
