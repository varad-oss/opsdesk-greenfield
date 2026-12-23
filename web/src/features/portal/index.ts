import { createElement } from 'react'
import type { AppRoute } from '@/app/routes'
import { AgencyHome } from './AgencyHome'
import { AlertsPage } from './AlertsPage'
import { RefundsPage } from './RefundsPage'
import { StaysPage } from './StaysPage'
import { SupplierAnswered, SupplierOverview } from './SupplierPages'

/** The agency and supplier screens that gather what each of them needs, from APIs the other features own. */
export const routes: AppRoute[] = [
  { path: '/agency/home', element: createElement(AgencyHome), roles: ['agency_user'], nav: { label: 'Home', section: 'agency', order: 0 } },
  { path: '/agency/refunds', element: createElement(RefundsPage), roles: ['agency_user'], nav: { label: 'Refunds', section: 'agency', order: 30 } },
  { path: '/agency/alerts', element: createElement(AlertsPage), roles: ['agency_user'], nav: { label: 'Travel alerts', section: 'agency', order: 40 } },
  { path: '/supplier/overview', element: createElement(SupplierOverview), roles: ['supplier'], nav: { label: 'Overview', section: 'supplier', order: 0 } },
  { path: '/supplier/stays', element: createElement(StaysPage), roles: ['supplier'], nav: { label: 'Stays', section: 'supplier', order: 3 } },
  { path: '/supplier/answered', element: createElement(SupplierAnswered), roles: ['supplier'], nav: { label: 'Answered', section: 'supplier', order: 5 } },
]
