import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { expect, test } from 'vitest'
import { setSession } from '@/api/session'
import { DEMO_USERS, toPrincipal } from '@/api/fixtures/iam/demo-users'
import { Providers } from '../Providers'
import { buildRoutes } from '../router'
import type { AppRoute } from '../routes'

const ROUTES: AppRoute[] = [
  { path: '/ops/triage', element: <h1>Triage page</h1>, roles: ['ops_lead'], nav: { label: 'Triage', section: 'ops', order: 1 } },
  { path: '/agency/tickets', element: <h1>Agency tickets page</h1>, roles: ['agency_user'], nav: { label: 'Tickets', section: 'agency', order: 1 } },
]

function open(path: string) {
  const router = createMemoryRouter(buildRoutes(ROUTES), { initialEntries: [path] })
  render(
    <Providers>
      <RouterProvider router={router} />
    </Providers>,
  )
  return { user: userEvent.setup(), router }
}

function signInAs(name: string) {
  const demo = DEMO_USERS.find((user) => user.name === name)!
  setSession({
    access_token: `mock.${demo.id}`,
    expires_at: new Date(Date.now() + 3_600_000).toISOString(),
    principal: toPrincipal(demo),
  })
}

test('signed-out visitors see the public homepage, not the sign-in form', () => {
  open('/')
  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(/Travel operations, resolved/)
  expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
  expect(screen.queryByLabelText('Password')).not.toBeInTheDocument()
  expect(screen.getByRole('banner')).toBeInTheDocument()
  expect(screen.getByRole('main')).toBeInTheDocument()
  expect(screen.getByRole('contentinfo')).toHaveTextContent(/synthetic data/)
})

test('the header links to each section on the page and to sign-in', () => {
  open('/')
  const nav = screen.getByRole('navigation', { name: 'Main' })
  for (const [label, hash] of [
    ['Product', '#product'],
    ['Capabilities', '#capabilities'],
    ['How it works', '#how-it-works'],
    ['Security', '#security'],
  ]) {
    const link = within(nav).getByRole('link', { name: label })
    expect(link).toHaveAttribute('href', hash)
    expect(document.getElementById(hash.slice(1))).not.toBeNull()
  }
  const header = screen.getByRole('banner')
  expect(within(header).getByRole('link', { name: 'Sign in' })).toHaveAttribute('href', '/login?mode=account')
  expect(within(header).getByRole('link', { name: 'Explore the demo' })).toHaveAttribute('href', '/login')
})

test('the hero shows a real screenshot of the product with a description', () => {
  open('/')
  const images = screen.getAllByRole('img')
  expect(images.length).toBeGreaterThanOrEqual(3)
  for (const image of images) {
    expect(image.getAttribute('src')).toMatch(/^\/home\//)
    expect(image.getAttribute('alt')!.length).toBeGreaterThan(20)
  }
})

test('the mobile menu opens and closes, and says whether it is open', async () => {
  const { user } = open('/')
  const toggle = screen.getByRole('button', { name: 'Menu' })
  expect(toggle).toHaveAttribute('aria-expanded', 'false')
  await user.click(toggle)
  expect(toggle).toHaveAttribute('aria-expanded', 'true')
  const menu = document.getElementById(toggle.getAttribute('aria-controls')!)!
  await user.click(within(menu).getByRole('link', { name: 'How it works' }))
  expect(toggle).toHaveAttribute('aria-expanded', 'false')
})

test('Explore the demo opens the sign-in page with the demo users', async () => {
  const { user } = open('/')
  await user.click(within(screen.getByRole('banner')).getByRole('link', { name: 'Explore the demo' }))
  expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
  expect(screen.getByRole('region', { name: 'Try the demo' })).toBeInTheDocument()
})

test('signed-in users opening / still go straight to their own section', async () => {
  signInAs('Vikram')
  open('/')
  expect(await screen.findByRole('heading', { name: 'Triage page' })).toBeInTheDocument()
})

test('signed-in agency users opening / go to the agency portal', async () => {
  signInAs('Priya')
  open('/')
  expect(await screen.findByRole('heading', { name: 'Agency tickets page' })).toBeInTheDocument()
})
