// The signed-in session: in memory, plus sessionStorage so a reload keeps it (contract section 5.2).
import { z } from 'zod'
import type { Principal } from './common'

export type Session = { access_token: string; expires_at: string; principal: Principal }

const KEY = 'opsdesk.session'
const stored = z.object({
  access_token: z.string().min(1),
  expires_at: z.string(),
  principal: z.object({ role: z.string(), display_name: z.string() }).loose(),
})

const listeners = new Set<() => void>()
let current: Session | null = load()

function load(): Session | null {
  try {
    const session = stored.parse(JSON.parse(sessionStorage.getItem(KEY) ?? '')) as unknown as Session
    return Date.parse(session.expires_at) > Date.now() ? session : null
  } catch {
    return null
  }
}

export const getSession = (): Session | null => current

export function setSession(session: Session | null): void {
  current = session
  if (session) sessionStorage.setItem(KEY, JSON.stringify(session))
  else sessionStorage.removeItem(KEY)
  listeners.forEach((notify) => notify())
}

export function onSessionChange(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}
