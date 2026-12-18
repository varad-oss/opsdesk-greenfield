import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useMemo, useSyncExternalStore } from 'react'
import { api } from '@/api/client'
import { getSession, onSessionChange, type Session, setSession } from '@/api/session'
import { type Auth, AuthContext } from './auth'

async function login(email: string, password: string) {
  const { data } = await api.POST('/api/v1/auth/login', { body: { email, password } })
  if (!data) throw new Error('Sign-in returned no session')
  const session = data as Session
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
