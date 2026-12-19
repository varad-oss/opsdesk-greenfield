import { LogOut } from 'lucide-react'
import type { ReactNode } from 'react'
import { Navigate, NavLink, Outlet, useLocation } from 'react-router'
import type { Role } from '@/api/common'
import { Button, EmptyState } from '@/design'
import { useAuth } from './auth'
import { Notifications } from './Notifications'
import { PresenceSelect } from './PresenceSelect'
import { type AppRoute, homeSection, type Section } from './routes'

const TITLES: Record<Section, string> = { agency: 'Agency portal', ops: 'Operations', supplier: 'Supplier portal' }

const navFor = (routes: AppRoute[], section: Section, role: Role) =>
  routes
    .filter((route) => route.nav?.section === section && route.roles.includes(role))
    .sort((a, b) => a.nav!.order - b.nav!.order)

/** Hides screens the role cannot use. The API enforces access; this only avoids dead ends. */
export function RequireRole({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const { principal } = useAuth()
  const location = useLocation()
  if (!principal) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  if (!roles.includes(principal.role)) return <Navigate to={`/${homeSection(principal.role)}`} replace />
  return children
}

function PortalLayout({ section, routes }: { section: Section; routes: AppRoute[] }) {
  const { principal, logout } = useAuth()
  if (!principal) return null
  const nav = navFor(routes, section, principal.role)
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-30 border-b border-line bg-surface">
        <div className="flex min-h-14 flex-wrap items-center gap-x-6 gap-y-1 px-5 py-2">
          <p className="font-semibold text-accent">
            OpsDesk <span className="ml-1 font-normal text-muted">{TITLES[section]}</span>
          </p>
          <nav aria-label="Main" className="order-last flex basis-full flex-wrap gap-1 xl:order-none xl:flex-1">
            {nav.map((route) => (
              <NavLink
                key={route.path}
                to={route.path}
                className="rounded-md px-3 py-1.5 text-sm text-muted hover:bg-sunken hover:text-ink aria-[current=page]:bg-accent-soft aria-[current=page]:font-medium aria-[current=page]:text-accent-strong"
              >
                {route.nav!.label}
              </NavLink>
            ))}
          </nav>
          <p className="ml-auto text-sm">{principal.display_name}</p>
          {section === 'ops' && <PresenceSelect />}
          {section !== 'supplier' && <Notifications />}
          <Button variant="ghost" size="sm" onClick={logout}>
            <LogOut aria-hidden /> Sign out
          </Button>
        </div>
      </header>
      <main className="flex-1 p-5">
        <Outlet />
      </main>
    </div>
  )
}

type LayoutProps = { routes: AppRoute[] }
export const AgencyLayout = ({ routes }: LayoutProps) => <PortalLayout section="agency" routes={routes} />
export const OpsLayout = ({ routes }: LayoutProps) => <PortalLayout section="ops" routes={routes} />
export const SupplierLayout = ({ routes }: LayoutProps) => <PortalLayout section="supplier" routes={routes} />

/** Opens the first screen the role can see. */
export function SectionHome({ section, routes }: { section: Section; routes: AppRoute[] }) {
  const { principal } = useAuth()
  const first = principal && navFor(routes, section, principal.role)[0]
  if (first) return <Navigate to={first.path} replace />
  return <EmptyState title="No screens here yet">They appear as each workstream ships its part.</EmptyState>
}
