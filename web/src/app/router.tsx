import { createBrowserRouter, Navigate, type RouteObject } from 'react-router'
import type { Role } from '@/api/common'
import { EmptyState } from '@/design'
import { routes as assistRoutes } from '@/features/assist'
import { routes as opsRoutes } from '@/features/ops'
import { routes as portalRoutes } from '@/features/portal'
import { routes as travelRoutes } from '@/features/travel'
import { useAuth } from './auth'
import { HomePage } from './home/HomePage'
import { AgencyLayout, OpsLayout, RequireRole, SectionHome, SupplierLayout } from './layouts'
import { LoginPage } from './LoginPage'
import { type AppRoute, homeSection, type Section, STAFF } from './routes'

const SECTIONS: { section: Section; roles: Role[]; Layout: typeof OpsLayout }[] = [
  { section: 'agency', roles: ['agency_user'], Layout: AgencyLayout },
  { section: 'ops', roles: STAFF, Layout: OpsLayout },
  { section: 'supplier', roles: ['supplier'], Layout: SupplierLayout },
]

/** Signed-in users go to their own section; everyone else sees the public homepage. */
function Home() {
  const { principal } = useAuth()
  return principal ? <Navigate to={`/${homeSection(principal.role)}`} replace /> : <HomePage />
}

const NotFound = () => (
  <main className="p-5">
    <EmptyState title="Page not found">
      <a className="text-accent underline" href="/">
        Go to your home page
      </a>
    </EmptyState>
  </main>
)

/** Features export `routes`; nothing here changes when a screen is added. */
export function buildRoutes(features: AppRoute[]): RouteObject[] {
  return [
    { path: '/', element: <Home /> },
    { path: '/login', element: <LoginPage /> },
    ...SECTIONS.map(({ section, roles, Layout }) => ({
      path: `/${section}`,
      element: (
        <RequireRole roles={roles}>
          <Layout routes={features} />
        </RequireRole>
      ),
      children: [
        { index: true, element: <SectionHome section={section} routes={features} /> },
        ...features
          .filter((route) => route.path.startsWith(`/${section}/`))
          .map((route) => ({
            path: route.path,
            element: <RequireRole roles={route.roles}>{route.element}</RequireRole>,
          })),
      ],
    })),
    { path: '*', element: <NotFound /> },
  ]
}

export const createAppRouter = () => createBrowserRouter(buildRoutes([...portalRoutes, ...opsRoutes, ...assistRoutes, ...travelRoutes]))
