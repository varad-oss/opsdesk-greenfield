import { createContext, useContext } from 'react'
import type { Principal } from '@/api/common'

export type Auth = {
  principal: Principal | null
  login: (email: string, password: string) => Promise<Principal>
  logout: () => void
}

export const AuthContext = createContext<Auth | null>(null)

export function useAuth(): Auth {
  const auth = useContext(AuthContext)
  if (!auth) throw new Error('useAuth needs an AuthProvider above it')
  return auth
}
