import { createElement } from 'react'
import { type AppRoute, STAFF } from '@/app/routes'
import { ComingSoon } from '@/design'
import { Bookings, BookingPage } from './Bookings'

export { BookingContextCard } from './Bookings'
export { DisruptionBanner, DocumentList, OperationsPanel, SideConversationsPanel } from './slots'

export const routes: AppRoute[] = [
  {
    path: '/agency/bookings',
    element: createElement(Bookings),
    roles: ['agency_user'],
    nav: { label: 'Bookings', section: 'agency', order: 20 },
  },
  { path: '/agency/bookings/:bookingRef', element: createElement(BookingPage), roles: ['agency_user'] },
  {
    path: '/ops/approvals',
    element: createElement(ComingSoon, { title: 'Approvals' }),
    roles: ['escalation_manager', 'ops_lead'],
  },
  { path: '/ops/disruptions', element: createElement(ComingSoon, { title: 'Disruptions' }), roles: STAFF },
  {
    path: '/supplier/inbox',
    element: createElement(ComingSoon, { title: 'Supplier inbox' }),
    roles: ['supplier'],
    nav: { label: 'Inbox', section: 'supplier', order: 1 },
  },
  {
    path: '/supplier/threads/:sideConversationId',
    element: createElement(ComingSoon, { title: 'Supplier conversation' }),
    roles: ['supplier'],
  },
]
