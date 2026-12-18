import createClient, { type Middleware } from 'openapi-fetch'
import type { Problem } from './common'
import type { paths as agent } from './generated/agent'
import type { paths as ai } from './generated/ai'
import type { paths as cases } from './generated/cases'
import type { paths as documents } from './generated/documents'
import type { paths as exports } from './generated/exports'
import type { paths as iam } from './generated/iam'
import type { paths as insights } from './generated/insights'
import type { paths as knowledge } from './generated/knowledge'
import type { paths as platform } from './generated/platform'
import type { paths as routing } from './generated/routing'
import type { paths as seed } from './generated/seed'
import type { paths as sla } from './generated/sla'
import type { paths as supply } from './generated/supply'
import type { paths as transactions } from './generated/transactions'
import type { paths as travel } from './generated/travel'
import { getSession, setSession } from './session'

// A module without routes generates Record<string, never>, which would erase every other path.
type Routes<P> = string extends keyof P ? unknown : P
type Paths = Routes<agent> &
  Routes<ai> &
  Routes<cases> &
  Routes<documents> &
  Routes<exports> &
  Routes<iam> &
  Routes<insights> &
  Routes<knowledge> &
  Routes<platform> &
  Routes<routing> &
  Routes<seed> &
  Routes<sla> &
  Routes<supply> &
  Routes<transactions> &
  Routes<travel>

export const API_BASE_URL: string = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000'

/** Every failed call throws this. Branch on `problem.code`, show `problem.detail`. */
export class ApiError extends Error {
  readonly problem: Problem
  constructor(problem: Problem) {
    super(problem.detail || problem.title)
    this.name = 'ApiError'
    this.problem = problem
  }
}

export async function toApiError(response: Response): Promise<ApiError> {
  const fallback: Problem = {
    type: 'about:blank',
    title: 'The server could not complete the request',
    status: response.status,
    detail: `The server answered with status ${response.status}.`,
    instance: new URL(response.url || API_BASE_URL || location.origin, location.origin).pathname,
    code: 'internal_error',
    trace_id: response.headers.get('X-Trace-Id') ?? '',
  }
  if (!response.headers.get('Content-Type')?.includes('json')) return new ApiError(fallback)
  const body: unknown = await response.json().catch(() => null)
  return new ApiError({ ...fallback, ...(body as Partial<Problem> | null) })
}

const auth: Middleware = {
  onRequest({ request }) {
    const session = getSession()
    if (session) request.headers.set('Authorization', `Bearer ${session.access_token}`)
    return request
  },
  async onResponse({ request, response }) {
    if (response.ok) return
    // The token expired or was revoked. A failed login carries no token and is left to the form.
    if (response.status === 401 && request.headers.has('Authorization')) setSession(null)
    throw await toApiError(response)
  },
}

// fetch is looked up per call so that test and mock interceptors apply.
export const api = createClient<Paths>({ baseUrl: API_BASE_URL, fetch: (request) => globalThis.fetch(request) })
api.use(auth)

export { useSse } from './sse'
