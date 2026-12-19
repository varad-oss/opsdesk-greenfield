import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { DEMO_USERS, toPrincipal } from '@/api/fixtures/iam/demo-users'
import { setSession } from '@/api/session'
import { Providers } from '@/app/Providers'
import { buildRoutes } from '@/app/router'
import { routes } from '.'

/** Opens a screen of this feature as a demo user, against the mock API. */
export function openAs(userId: string, path: string) {
  const principal = toPrincipal(DEMO_USERS.find((user) => user.id === userId)!)
  setSession({ access_token: `mock.${userId}`, expires_at: new Date(Date.now() + 3_600_000).toISOString(), principal })
  const router = createMemoryRouter(buildRoutes(routes), { initialEntries: [path] })
  render(
    <Providers>
      <RouterProvider router={router} />
    </Providers>,
  )
  return userEvent.setup()
}
