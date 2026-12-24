import {
  AlarmClock,
  BadgeIndianRupee,
  BarChart3,
  BedDouble,
  CheckCheck,
  CloudAlert,
  CloudLightning,
  Download,
  FlaskConical,
  House,
  Inbox,
  LayoutDashboard,
  ListFilter,
  LogOut,
  type LucideIcon,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Plane,
  Search,
  ShieldCheck,
  Siren,
  Sparkles,
  Ticket,
  UserRound,
  X,
} from 'lucide-react'
import { Dialog } from 'radix-ui'
import { type ReactNode, useState } from 'react'
import { Link, Navigate, NavLink, Outlet, useLocation } from 'react-router'
import type { Role } from '@/api/common'
import { Button, cn, EmptyState, LogoMark } from '@/design'
import { useAuth } from './auth'
import { Notifications } from './Notifications'
import { PresenceSelect } from './PresenceSelect'
import { type AppRoute, homeSection, type Section } from './routes'

const TITLES: Record<Section, string> = { agency: 'Agency portal', ops: 'Operations', supplier: 'Supplier portal' }

export const ROLE_LABELS: Record<Role, string> = {
  agency_user: 'Travel agency',
  ops_agent: 'Ops agent',
  escalation_manager: 'Escalation manager',
  ops_lead: 'Ops lead',
  admin: 'Admin',
  supplier: 'Supplier',
  system: 'System',
}

/**
 * Sidebar groups, by the job a screen serves. Feature folders only declare a label and an order;
 * a screen that is not listed here still appears, under "More", so nothing is hidden by accident.
 */
const GROUPS: { title?: string; paths: string[] }[] = [
  { paths: ['/ops/overview'] },
  { title: 'Queues', paths: ['/ops/triage', '/ops/mine', '/ops/at-risk', '/ops/escalations'] },
  { title: 'Bookings and decisions', paths: ['/ops/browse', '/ops/approvals', '/ops/disruptions'] },
  { title: 'Reporting', paths: ['/ops/insights', '/ops/exports', '/ops/evals'] },
]

const ICONS: Record<string, LucideIcon> = {
  '/ops/overview': LayoutDashboard,
  '/ops/triage': ListFilter,
  '/ops/mine': UserRound,
  '/ops/at-risk': AlarmClock,
  '/ops/escalations': Siren,
  '/ops/browse': Search,
  '/ops/approvals': ShieldCheck,
  '/ops/disruptions': CloudLightning,
  '/ops/insights': BarChart3,
  '/ops/exports': Download,
  '/ops/evals': FlaskConical,
  '/agency/home': House,
  '/agency/assist': Sparkles,
  '/agency/tickets': Ticket,
  '/agency/bookings': Plane,
  '/agency/refunds': BadgeIndianRupee,
  '/agency/alerts': CloudAlert,
  '/supplier/overview': LayoutDashboard,
  '/supplier/inbox': Inbox,
  '/supplier/stays': BedDouble,
  '/supplier/answered': CheckCheck,
}

/** Names for screens that are not in the sidebar, shown as the last breadcrumb. */
const DETAIL_LABELS: [RegExp, string][] = [
  [/^\/(ops|agency)\/tickets\/[^/]+/, 'Ticket'],
  [/^\/agency\/bookings\/[^/]+/, 'Booking'],
  [/^\/agency\/assist\/[^/]+/, 'Assistant session'],
  [/^\/ops\/agent\/runs\/[^/]+/, 'Agent run'],
  [/^\/supplier\/threads\/[^/]+/, 'Conversation'],
]

const SIDEBAR_KEY = 'opsdesk.sidebar'

const navFor = (routes: AppRoute[], section: Section, role: Role) =>
  routes
    .filter((route) => route.nav?.section === section && route.roles.includes(role))
    .sort((a, b) => a.nav!.order - b.nav!.order)

function grouped(nav: AppRoute[]) {
  const placed = new Set<string>()
  const groups: { title?: string; items: AppRoute[] }[] = GROUPS.map((group) => {
    const items = group.paths.flatMap((path) => nav.filter((route) => route.path === path))
    items.forEach((route) => placed.add(route.path))
    return { title: group.title, items }
  })
  const rest = nav.filter((route) => !placed.has(route.path))
  const anyTitled = groups.some((group) => group.title && group.items.length)
  groups.push({ title: anyTitled ? 'More' : undefined, items: rest })
  return groups.filter((group) => group.items.length)
}

function currentLabel(pathname: string, nav: AppRoute[]) {
  const match = nav.find((route) => pathname === route.path || pathname.startsWith(`${route.path}/`))
  if (match) return match.nav!.label
  return DETAIL_LABELS.find(([pattern]) => pattern.test(pathname))?.[1]
}

/** Hides screens the role cannot use. The API enforces access; this only avoids dead ends. */
export function RequireRole({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const { principal } = useAuth()
  const location = useLocation()
  if (!principal) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  if (!roles.includes(principal.role)) return <Navigate to={`/${homeSection(principal.role)}`} replace />
  return children
}

function NavList({ nav, collapsed, onNavigate }: { nav: AppRoute[]; collapsed: boolean; onNavigate?: () => void }) {
  return (
    <nav aria-label="Main" className="grid gap-4">
      {grouped(nav).map((group, index) => (
        <div key={group.title ?? index}>
          {group.title &&
            (collapsed ? (
              <hr className="mx-2 mb-2 border-band-line" />
            ) : (
              <p className="mb-1 px-3 text-xs font-medium text-on-band-muted">{group.title}</p>
            ))}
          <ul className="grid gap-0.5">
            {group.items.map((route) => {
              const Icon = ICONS[route.path] ?? LayoutDashboard
              return (
                <li key={route.path}>
                  <NavLink
                    to={route.path}
                    onClick={onNavigate}
                    title={collapsed ? route.nav!.label : undefined}
                    className={cn(
                      'relative flex h-9 items-center gap-3 rounded-md px-3 text-sm text-on-band-muted transition-colors hover:bg-white/10 hover:text-on-band focus-visible:outline-on-band',
                      'aria-[current=page]:bg-surface aria-[current=page]:font-medium aria-[current=page]:text-accent-strong aria-[current=page]:shadow-raised',
                      'aria-[current=page]:before:absolute aria-[current=page]:before:inset-y-2 aria-[current=page]:before:left-0 aria-[current=page]:before:w-[3px] aria-[current=page]:before:rounded-full aria-[current=page]:before:bg-brand-orange',
                      collapsed && 'justify-center px-0',
                    )}
                  >
                    <Icon aria-hidden className="size-4 shrink-0" />
                    <span className={cn(collapsed && 'sr-only')}>{route.nav!.label}</span>
                  </NavLink>
                </li>
              )
            })}
          </ul>
        </div>
      ))}
    </nav>
  )
}

function Brand({ section, collapsed }: { section: Section; collapsed: boolean }) {
  return (
    <Link
      to={`/${section}`}
      className={cn(
        'flex h-14 shrink-0 items-center gap-2.5 rounded-md px-3 text-on-band focus-visible:outline-on-band',
        collapsed && 'justify-center px-0',
      )}
    >
      <LogoMark tone="band" />
      <span className={cn('leading-tight', collapsed && 'sr-only')}>
        <span className="block font-semibold tracking-tight">OpsDesk</span>
        <span className="block text-xs text-on-band-muted">{TITLES[section]}</span>
      </span>
    </Link>
  )
}

function readCollapsed() {
  try {
    return localStorage.getItem(SIDEBAR_KEY) === 'collapsed'
  } catch {
    return false
  }
}

function initials(name: string) {
  const parts = name.trim().split(/\s+/)
  return ((parts[0]?.[0] ?? '') + (parts.length > 1 ? (parts.at(-1)?.[0] ?? '') : '')).toUpperCase()
}

function PortalLayout({ section, routes }: { section: Section; routes: AppRoute[] }) {
  const { principal, logout } = useAuth()
  const { pathname } = useLocation()
  const [collapsed, setCollapsed] = useState(readCollapsed)
  const [drawerOpen, setDrawerOpen] = useState(false)
  if (!principal) return null
  const nav = navFor(routes, section, principal.role)
  const here = currentLabel(pathname, nav)

  function toggle() {
    const next = !collapsed
    setCollapsed(next)
    try {
      localStorage.setItem(SIDEBAR_KEY, next ? 'collapsed' : 'expanded')
    } catch {
      // Private browsing can refuse storage; the choice then lasts for this visit only.
    }
  }

  return (
    <div className="flex min-h-dvh">
      <a
        href="#main"
        className="sr-only rounded-md bg-surface px-3 py-2 text-sm font-medium focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50"
      >
        Skip to content
      </a>

      <aside
        className={cn(
          'sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-band-line bg-band pb-3 text-on-band lg:flex',
          collapsed ? 'w-16 px-2' : 'w-60 px-3',
        )}
      >
        <Brand section={section} collapsed={collapsed} />
        <div className="mt-3 flex-1 overflow-y-auto">
          <NavList nav={nav} collapsed={collapsed} />
        </div>
        <button
          type="button"
          onClick={toggle}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          className={cn(
            'mt-3 flex h-9 items-center gap-3 rounded-md px-3 text-sm text-on-band-muted hover:bg-white/10 hover:text-on-band focus-visible:outline-on-band',
            collapsed && 'justify-center px-0',
          )}
        >
          {collapsed ? <PanelLeftOpen aria-hidden className="size-4" /> : <PanelLeftClose aria-hidden className="size-4" />}
          {!collapsed && <span aria-hidden>Collapse</span>}
        </button>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line bg-surface px-4 sm:px-6">
          <Dialog.Root open={drawerOpen} onOpenChange={setDrawerOpen}>
            <Dialog.Trigger asChild>
              <Button variant="ghost" size="icon" className="-ml-2 lg:hidden" aria-label="Open menu">
                <Menu aria-hidden />
              </Button>
            </Dialog.Trigger>
            <Dialog.Portal>
              <Dialog.Overlay className="fixed inset-0 z-40 bg-ink/50 lg:hidden" />
              <Dialog.Content
                aria-describedby={undefined}
                className="fixed inset-y-0 left-0 z-50 flex w-[min(18rem,85vw)] flex-col bg-band px-3 pb-4 text-on-band shadow-xl lg:hidden"
              >
                <Dialog.Title className="sr-only">Menu</Dialog.Title>
                <div className="flex items-center justify-between">
                  <Brand section={section} collapsed={false} />
                  <Dialog.Close
                    aria-label="Close menu"
                    className="grid size-9 place-items-center rounded-md text-on-band-muted hover:bg-white/10 hover:text-on-band focus-visible:outline-on-band"
                  >
                    <X aria-hidden className="size-4" />
                  </Dialog.Close>
                </div>
                <div className="mt-3 flex-1 overflow-y-auto">
                  <NavList nav={nav} collapsed={false} onNavigate={() => setDrawerOpen(false)} />
                </div>
                <div className="mt-3 grid gap-2 rounded-lg bg-surface p-3 text-ink shadow-raised">
                  <p className="leading-tight text-ink">
                    <span className="block text-sm font-medium">{principal.display_name}</span>
                    <span className="block text-xs text-muted">{ROLE_LABELS[principal.role]}</span>
                  </p>
                  {section === 'ops' && <PresenceSelect />}
                </div>
              </Dialog.Content>
            </Dialog.Portal>
          </Dialog.Root>

          <ol aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-sm">
            <li className={cn('shrink-0', here ? 'hidden text-muted sm:block' : 'font-medium')}>
              {here ? (
                <Link to={`/${section}`} className="rounded hover:text-ink hover:underline">
                  {TITLES[section]}
                </Link>
              ) : (
                TITLES[section]
              )}
            </li>
            {here && (
              <>
                <li aria-hidden className="hidden text-muted sm:block">
                  /
                </li>
                <li aria-current="page" className="truncate font-medium">
                  {here}
                </li>
              </>
            )}
          </ol>

          <div className="ml-auto flex shrink-0 items-center gap-1 sm:gap-2">
            {section === 'ops' && (
              <span className="hidden sm:block">
                <PresenceSelect />
              </span>
            )}
            {section !== 'supplier' && <Notifications />}
            <div className="flex items-center gap-2 border-l border-line pl-2 sm:pl-3">
              <span
                aria-hidden
                className="grid size-8 shrink-0 place-items-center rounded-full bg-accent-soft text-xs font-semibold text-accent-strong"
              >
                {initials(principal.display_name)}
              </span>
              <span className="hidden leading-tight md:block">
                <span className="block text-sm font-medium">{principal.display_name}</span>
                <span className="block text-xs text-muted">{ROLE_LABELS[principal.role]}</span>
              </span>
              <span className="sr-only md:hidden">
                {principal.display_name}, {ROLE_LABELS[principal.role]}
              </span>
            </div>
            <Button variant="ghost" size="sm" onClick={logout} aria-label="Sign out" title="Sign out">
              <LogOut aria-hidden />
              <span className="hidden sm:inline">Sign out</span>
            </Button>
          </div>
        </header>

        <main id="main" tabIndex={-1} className="flex-1 px-4 py-6 outline-none sm:px-6 lg:px-8">
          <div className="mx-auto w-full max-w-[1440px]">
            <Outlet />
          </div>
        </main>
      </div>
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
