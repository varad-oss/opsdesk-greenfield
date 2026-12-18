import type { ReactNode } from 'react'
import type { Role } from '@/api/common'

export type Section = 'agency' | 'ops' | 'supplier'

/** What each feature folder exports as `routes` (contract section 15.1). */
export type AppRoute = {
  path: string
  element: ReactNode
  roles: Role[]
  nav?: { label: string; section: Section; order: number }
}

export const STAFF: Role[] = ['ops_agent', 'escalation_manager', 'ops_lead', 'admin']

export function homeSection(role: Role): Section {
  if (role === 'agency_user') return 'agency'
  return role === 'supplier' ? 'supplier' : 'ops'
}
