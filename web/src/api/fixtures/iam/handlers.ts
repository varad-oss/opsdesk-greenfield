import { http, HttpResponse } from 'msw'
import { DEMO_PASSWORD, DEMO_USERS, toPrincipal } from './demo-users'

export const handlers = [
  http.post('*/api/v1/auth/login', async ({ request }) => {
    const { email, password } = (await request.json()) as { email: string; password: string }
    const user = DEMO_USERS.find((u) => u.email === email)
    if (!user || password !== DEMO_PASSWORD) {
      const problem = {
        type: 'https://opsdesk.example/problems/unauthenticated',
        title: 'Sign in to continue',
        status: 401,
        detail: 'The email or password is not correct.',
        instance: '/api/v1/auth/login',
        code: 'unauthenticated',
        trace_id: 'mock',
      }
      return HttpResponse.json(problem, { status: 401, headers: { 'Content-Type': 'application/problem+json' } })
    }
    return HttpResponse.json({
      access_token: `mock.${user.id}`,
      token_type: 'bearer',
      expires_at: new Date(Date.now() + 8 * 3_600_000).toISOString(),
      principal: toPrincipal(user),
    })
  }),
]
