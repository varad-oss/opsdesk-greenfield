import { createElement } from 'react'
import { type AppRoute, STAFF } from '@/app/routes'
import { ApprovalsPage } from './Approvals'
import { DisruptionsPage } from './Disruptions'
import { SupplierInbox, SupplierThread } from './Supplier'
import { Bookings, BookingPage } from './Bookings'

export { BookingContextCard } from './Bookings'
export { DisruptionBanner } from './Alerts'
export { DocumentAnalysisView, DocumentList } from './slots'
export { OperationsPanel } from './Operations'
export { SideConversationsPanel } from './Supplier'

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
    element: createElement(ApprovalsPage),
    nav: { label: 'Approvals', section: 'ops', order: 32 },
    roles: ['escalation_manager', 'ops_lead'],
  },
  {
    path: '/ops/disruptions',
    element: createElement(DisruptionsPage),
    roles: STAFF,
    nav: { label: 'Disruptions', section: 'ops', order: 35 },
  },
  {
    path: '/supplier/inbox',
    element: createElement(SupplierInbox),
    roles: ['supplier'],
    nav: { label: 'Inbox', section: 'supplier', order: 1 },
  },
  {
    path: '/supplier/threads/:sideConversationId',
    element: createElement(SupplierThread),
    roles: ['supplier'],
  },
]
