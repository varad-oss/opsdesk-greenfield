import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useMemo, useSyncExternalStore } from 'react'
import { API_BASE_URL, toApiError } from '@/api/client'
import { getSession, onSessionChange, type Session, setSession } from '@/api/session'
import { type Auth, AuthContext } from './auth'

async function login(email: string, password: string) {
  // Plain fetch until the iam routes are in the generated types (M2-02).
  const response = await fetch(`${API_BASE_URL}/api/v1/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  })
  if (!response.ok) throw await toApiError(response)
  const session = (await response.json()) as Session
  setSession(session)
  return session.principal
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const session = useSyncExternalStore(onSessionChange, getSession)
  const queries = useQueryClient()
  const userId = session?.principal.user_id

  // Cached data belongs to one user: drop it when the user changes or signs out.
  useEffect(() => () => queries.clear(), [queries, userId])

  const auth = useMemo<Auth>(
    () => ({ principal: session?.principal ?? null, login, logout: () => setSession(null) }),
    [session],
  )
  return <AuthContext value={auth}>{children}</AuthContext>
}
