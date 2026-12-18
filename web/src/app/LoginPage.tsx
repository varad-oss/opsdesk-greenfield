import { type FormEvent, useState } from 'react'
import { Navigate, useLocation } from 'react-router'
import { ApiError } from '@/api/client'
import { DEMO_PASSWORD, DEMO_USERS } from '@/api/fixtures/iam/demo-users'
import { Button, Input } from '@/design'
import { useAuth } from './auth'
import { homeSection } from './routes'

const GROUPS = [
  { title: 'Travel agencies', section: 'agency' },
  { title: 'TBO operations', section: 'ops' },
  { title: 'Suppliers', section: 'supplier' },
] as const

export function LoginPage() {
  const { principal, login } = useAuth()
  const from = (useLocation().state as { from?: string } | null)?.from
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (principal) {
    const home = `/${homeSection(principal.role)}`
    return <Navigate to={from?.startsWith(home) ? from : home} replace />
  }

  async function signIn(withEmail: string, withPassword: string) {
    setBusy(true)
    setError(null)
    try {
      await login(withEmail, withPassword)
    } catch (cause) {
      setError(
        cause instanceof ApiError ? cause.problem.detail : 'The server is not reachable. Check that the API is running.',
      )
      setBusy(false)
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    void signIn(email, password)
  }

  return (
    <main className="mx-auto grid min-h-dvh max-w-5xl content-center gap-10 px-6 py-12 md:grid-cols-[18rem_1fr] md:gap-16">
      <div>
        <p className="text-2xl font-semibold tracking-tight text-accent">OpsDesk</p>
        <h1 className="mt-6 text-lg font-semibold">Sign in</h1>
        <form onSubmit={submit} className="mt-4 grid gap-3">
          <label className="grid gap-1 text-sm font-medium">
            Email
            <Input type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label className="grid gap-1 text-sm font-medium">
            Password
            <Input
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          <Button type="submit" disabled={busy}>
            {busy ? 'Signing in' : 'Sign in'}
          </Button>
          {error && (
            <p role="alert" className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">
              {error}
            </p>
          )}
        </form>
      </div>

      <section aria-labelledby="demo-users">
        <h2 id="demo-users" className="text-lg font-semibold">
          Demo users
        </h2>
        <p className="mt-1 text-sm text-muted">Choose one to sign in. All data is synthetic.</p>
        {GROUPS.map((group) => (
          <div key={group.section} className="mt-5">
            <h3 className="text-sm font-medium text-muted">{group.title}</h3>
            <ul className="mt-2 grid gap-2 sm:grid-cols-2">
              {DEMO_USERS.filter((user) => homeSection(user.role) === group.section).map((user) => (
                <li key={user.id}>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void signIn(user.email, DEMO_PASSWORD)}
                    className="w-full rounded-md border border-line bg-surface px-3 py-2 text-left text-sm transition-colors hover:border-accent disabled:opacity-50"
                  >
                    <span className="font-medium">{user.name}</span> <span className="block text-muted">{user.note}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </section>
    </main>
  )
}
