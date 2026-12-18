import { render, screen } from '@testing-library/react'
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
  const user = open('/')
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
