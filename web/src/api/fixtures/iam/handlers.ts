import { http, HttpResponse } from 'msw'
import { DEMO_PASSWORD, DEMO_USERS, toPrincipal } from './demo-users'

const AGENCIES = [
  ['agy_mns', 'MNS', 'Monsoon Trails', 'Mumbai', 'IN', 'india', 'Asia/Kolkata'],
  ['agy_bnr', 'BNR', 'Banyan Route Travels', 'Bengaluru', 'IN', 'india', 'Asia/Kolkata'],
  ['agy_flc', 'FLC', 'Falcon Crest Tours', 'Dubai', 'AE', 'middle_east', 'Asia/Dubai'],
  ['agy_mrl', 'MRL', 'Merlion Path Holidays', 'Singapore', 'SG', 'southeast_asia', 'Asia/Singapore'],
].map(([id, code, name, city, country, home_region, timezone]) => ({ id, code, name, city, country, home_region, timezone }))

type Status = 'online' | 'away' | 'offline'
const presence = new Map<string, Status>()
const statusOf = (id: string) => presence.get(id) ?? (id === 'usr_omar' ? 'offline' : 'online')
const asPresence = (user_id: string) => ({ user_id, status: statusOf(user_id), updated_at: new Date().toISOString() })
const me = (request: Request) => request.headers.get('Authorization')?.replace('Bearer mock.', '') ?? ''

/** Tests call this first, so that one test never sees the changes of another. */
export const resetPresence = () => presence.clear()

export const handlers = [
  http.get('*/api/v1/presence', () =>
    HttpResponse.json(DEMO_USERS.filter((user) => user.email.includes('tbo-ops')).map(({ id }) => asPresence(id))),
  ),
  http.get('*/api/v1/presence/me', ({ request }) => HttpResponse.json(asPresence(me(request)))),
  http.put('*/api/v1/presence/me', async ({ request }) => {
    presence.set(me(request), ((await request.json()) as { status: Status }).status)
    return HttpResponse.json(asPresence(me(request)))
  }),
  http.get('*/api/v1/agencies', () => HttpResponse.json({ items: AGENCIES, next_cursor: null })),
  http.get('*/api/v1/users', () =>
    HttpResponse.json({
      items: DEMO_USERS.map(({ id, email, name, role, region }) => ({
        id,
        email,
        display_name: name,
        role,
        region: region ?? null,
        skills: [],
        is_active: true,
      })),
      next_cursor: null,
    }),
  ),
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
