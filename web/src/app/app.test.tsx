import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { expect, test } from 'vitest'
import { api, ApiError } from '@/api/client'
import { getSession } from '@/api/session'
import { server } from '@/mocks/server'
import { Providers } from './Providers'
import { buildRoutes } from './router'
import type { AppRoute } from './routes'

const ROUTES: AppRoute[] = [
  { path: '/ops/triage', element: <h1>Triage page</h1>, roles: ['ops_agent', 'ops_lead'], nav: { label: 'Triage', section: 'ops', order: 1 } },
  { path: '/ops/insights', element: <h1>Insights page</h1>, roles: ['ops_lead'], nav: { label: 'Insights', section: 'ops', order: 2 } },
  { path: '/agency/tickets', element: <h1>Agency tickets page</h1>, roles: ['agency_user'], nav: { label: 'Tickets', section: 'agency', order: 1 } },
]

function open(path: string) {
  const router = createMemoryRouter(buildRoutes(ROUTES), { initialEntries: [path] })
  render(
    <Providers>
      <RouterProvider router={router} />
    </Providers>,
  )
  return userEvent.setup()
}

test('signed-out visitors are sent to login and returned to the page they asked for', async () => {
  const user = open('/ops/insights')
  await user.click(await screen.findByRole('button', { name: /Vikram/ }))
  expect(await screen.findByRole('heading', { name: 'Insights page' })).toBeInTheDocument()
})

test('a role sees only its own navigation and cannot open other screens', async () => {
  const user = open('/ops/insights')
  await user.click(await screen.findByRole('button', { name: /Anita/ }))
  expect(await screen.findByRole('heading', { name: 'Triage page' })).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Insights' })).not.toBeInTheDocument()
})

test('agency users land in the agency portal and can sign out', async () => {
  const user = open('/login')
  await user.click(await screen.findByRole('button', { name: /Priya/ }))
  expect(await screen.findByRole('heading', { name: 'Agency tickets page' })).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Sign out' }))
  expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
  expect(getSession()).toBeNull()
})

test('a wrong password shows the reason from the server', async () => {
  const user = open('/login')
  await user.type(screen.getByLabelText('Email'), 'priya@monsoontrails.example')
  await user.type(screen.getByLabelText('Password'), 'wrong')
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('The email or password is not correct.')
})

test('API calls send the token, and a rejected token signs the user out', async () => {
  const user = open('/login')
  await user.click(screen.getByRole('button', { name: /Priya/ }))
  await screen.findByRole('heading', { name: 'Agency tickets page' })

  let sent: string | null = null
  server.use(
    http.get('*/api/v1/health', ({ request }) => {
      sent = request.headers.get('Authorization')
      return HttpResponse.json({ code: 'unauthenticated', detail: 'Expired', status: 401 }, { status: 401 })
    }),
  )
  const failure = await api.GET('/api/v1/health').catch((error: unknown) => error)
  expect(failure).toBeInstanceOf(ApiError)
  expect((failure as ApiError).problem.code).toBe('unauthenticated')
  expect(sent).toBe('Bearer mock.usr_priya_mns')
  expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
})

test('the sidebar groups screens by job and the header says where you are and who you are', async () => {
  const user = open('/login')
  await user.click(await screen.findByRole('button', { name: /Vikram/ }))
  await screen.findByRole('heading', { name: 'Triage page' })
  const nav = screen.getByRole('navigation', { name: 'Main' })
  expect(nav).toHaveTextContent('Queues')
  expect(nav).toHaveTextContent('Reporting')
  expect(screen.getByRole('link', { name: 'Triage' })).toHaveAttribute('aria-current', 'page')
  const banner = screen.getByRole('banner')
  expect(banner).toHaveTextContent('Operations')
  expect(banner).toHaveTextContent('Triage')
  expect(banner).toHaveTextContent('Vikram')
  expect(banner).toHaveTextContent('Ops lead')
})

test('the sidebar collapses to icons, keeps link names, and remembers the choice', async () => {
  const user = open('/login')
  await user.click(await screen.findByRole('button', { name: /Vikram/ }))
  await screen.findByRole('heading', { name: 'Triage page' })
  await user.click(screen.getByRole('button', { name: 'Collapse sidebar' }))
  expect(screen.getByRole('button', { name: 'Expand sidebar' })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Insights' })).toBeInTheDocument()
  expect(localStorage.getItem('opsdesk.sidebar')).toBe('collapsed')
  await user.click(screen.getByRole('button', { name: 'Expand sidebar' }))
  expect(localStorage.getItem('opsdesk.sidebar')).toBe('expanded')
})

test('on small screens the menu button opens the navigation in a drawer that closes after a choice', async () => {
  const user = open('/login')
  await user.click(await screen.findByRole('button', { name: /Vikram/ }))
  await screen.findByRole('heading', { name: 'Triage page' })
  const menu = screen.getByRole('button', { name: 'Open menu' })
  expect(menu).toHaveAttribute('aria-expanded', 'false')
  await user.click(menu)
  const drawer = await screen.findByRole('dialog', { name: 'Menu' })
  await user.click(within(drawer).getByRole('link', { name: 'Insights' }))
  expect(await screen.findByRole('heading', { name: 'Insights page' })).toBeInTheDocument()
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
})

test('sign-in explains empty fields, can show the password, and offers a way home', async () => {
  const user = open('/login')
  expect(screen.getByRole('link', { name: /OpsDesk home/ })).toHaveAttribute('href', '/')
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(screen.getByText('Enter your email address.')).toBeInTheDocument()
  expect(screen.getByText('Enter your password.')).toBeInTheDocument()
  expect(screen.getByLabelText('Email')).toHaveAttribute('aria-invalid', 'true')
  const password = screen.getByLabelText('Password')
  await user.type(password, 'secret')
  expect(password).toHaveAttribute('type', 'password')
  await user.click(screen.getByRole('button', { name: 'Show' }))
  expect(password).toHaveAttribute('type', 'text')
  expect(screen.getByRole('button', { name: 'Hide' })).toHaveAttribute('aria-pressed', 'true')
})

test('the demo picker groups people by where they work and says the data is synthetic', async () => {
  open('/login')
  const demo = screen.getByRole('region', { name: /Demo users/ })
  expect(within(demo).getAllByRole('button')).toHaveLength(14)
  for (const group of ['Travel agencies', 'TBO operations', 'Suppliers']) {
    expect(within(demo).getByRole('heading', { name: group })).toBeInTheDocument()
  }
  expect(screen.getByText(/synthetic/i)).toBeInTheDocument()
})
