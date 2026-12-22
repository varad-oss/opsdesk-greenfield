import { ArrowLeft, Building2, Headset, Hotel, LoaderCircle } from 'lucide-react'
import { type FormEvent, useId, useState } from 'react'
import { Link, Navigate, useLocation } from 'react-router'
import { ApiError } from '@/api/client'
import { DEMO_PASSWORD, DEMO_USERS } from '@/api/fixtures/iam/demo-users'
import { Button, cn, Input } from '@/design'
import { useAuth } from './auth'
import { homeSection } from './routes'

const GROUPS = [
  {
    title: 'Travel agencies',
    section: 'agency',
    icon: Building2,
    about: 'Raise an issue against a booking, ask the assistant, follow replies.',
  },
  {
    title: 'TBO operations',
    section: 'ops',
    icon: Headset,
    about: 'Triage queues by deadline, investigate, approve, resolve.',
  },
  { title: 'Suppliers', section: 'supplier', icon: Hotel, about: 'Answer questions from the desk about a reservation.' },
] as const

export function LoginPage() {
  const { principal, login } = useAuth()
  const from = (useLocation().state as { from?: string } | null)?.from
  const ids = { email: useId(), password: useId(), emailError: useId(), passwordError: useId() }
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [shown, setShown] = useState(false)
  const [missing, setMissing] = useState({ email: false, password: false })
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)

  if (principal) {
    const home = `/${homeSection(principal.role)}`
    return <Navigate to={from?.startsWith(home) ? from : home} replace />
  }

  async function signIn(withEmail: string, withPassword: string) {
    setBusy(withEmail)
    setError(null)
    try {
      await login(withEmail, withPassword)
    } catch (cause) {
      setError(
        cause instanceof ApiError ? cause.problem.detail : 'The server is not reachable. Check that the API is running.',
      )
      setBusy(null)
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    const gaps = { email: !email.trim(), password: !password }
    setMissing(gaps)
    if (gaps.email || gaps.password) return
    void signIn(email.trim(), password)
  }

  const formBusy = busy !== null && busy === email.trim()

  return (
    <div className="grid min-h-dvh lg:grid-cols-[20rem_1fr] xl:grid-cols-[28rem_1fr]">
      <aside className="flex flex-col bg-navy px-6 py-6 text-on-navy sm:px-10 lg:px-8 lg:py-10 xl:px-10">
        <Link
          to="/"
          className="inline-flex w-fit items-center gap-2 rounded-md text-sm text-on-navy-muted hover:text-on-navy focus-visible:outline-accent-on-navy"
        >
          <ArrowLeft aria-hidden className="size-4" />
          Back to OpsDesk home
        </Link>
        <div className="mt-8 flex items-center gap-2.5 lg:mt-auto">
          <span aria-hidden className="grid size-8 place-items-center rounded-md bg-accent-on-navy font-bold text-navy-strong">
            O
          </span>
          <span className="text-lg font-semibold tracking-tight">OpsDesk</span>
        </div>
        <p className="mt-4 max-w-sm text-2xl leading-snug font-semibold tracking-tight text-balance">
          One desk for every booking problem, from the agency’s first message to the supplier’s reply.
        </p>
        <ul className="mt-8 hidden gap-5 text-sm lg:grid">
          {GROUPS.map(({ title, icon: Icon, about }) => (
            <li key={title} className="flex gap-3">
              <Icon aria-hidden className="mt-0.5 size-4 shrink-0 text-accent-on-navy" />
              <span>
                <span className="block font-medium">{title}</span>
                <span className="text-on-navy-muted">{about}</span>
              </span>
            </li>
          ))}
        </ul>
        <p className="mt-8 text-xs text-on-navy-muted lg:mt-auto">
          A demonstration with synthetic data: no real bookings, travellers, suppliers or payments.
        </p>
      </aside>

      <main className="flex justify-center px-5 py-10 sm:px-10 lg:items-center lg:py-12">
        <div className="w-full max-w-3xl">
          <h1 className="text-2xl font-semibold tracking-tight">Sign in</h1>
          <p className="mt-1 text-sm text-muted">Use your OpsDesk account, or step in as one of the demo users below.</p>

          <form onSubmit={submit} noValidate className="mt-6 grid gap-4 sm:max-w-sm">
            <div className="grid gap-1.5">
              <label htmlFor={ids.email} className="text-sm font-medium">
                Email
              </label>
              <Input
                id={ids.email}
                type="email"
                autoComplete="username"
                value={email}
                aria-invalid={missing.email || undefined}
                aria-describedby={missing.email ? ids.emailError : undefined}
                onChange={(e) => {
                  setEmail(e.target.value)
                  if (missing.email) setMissing((m) => ({ ...m, email: false }))
                }}
              />
              {missing.email && (
                <p id={ids.emailError} className="text-sm text-danger">
                  Enter your email address.
                </p>
              )}
            </div>
            <div className="grid gap-1.5">
              <label htmlFor={ids.password} className="text-sm font-medium">
                Password
              </label>
              <div className="relative">
                <Input
                  id={ids.password}
                  type={shown ? 'text' : 'password'}
                  autoComplete="current-password"
                  className="pr-16"
                  value={password}
                  aria-invalid={missing.password || undefined}
                  aria-describedby={missing.password ? ids.passwordError : undefined}
                  onChange={(e) => {
                    setPassword(e.target.value)
                    if (missing.password) setMissing((m) => ({ ...m, password: false }))
                  }}
                />
                <button
                  type="button"
                  aria-pressed={shown}
                  aria-controls={ids.password}
                  onClick={() => setShown((value) => !value)}
                  className="absolute inset-y-1 right-1 rounded px-2.5 text-xs font-medium text-muted hover:bg-sunken hover:text-ink"
                >
                  {shown ? 'Hide' : 'Show'}
                </button>
              </div>
              {missing.password && (
                <p id={ids.passwordError} className="text-sm text-danger">
                  Enter your password.
                </p>
              )}
            </div>
            <Button type="submit" disabled={busy !== null}>
              {formBusy && <LoaderCircle aria-hidden className="animate-spin motion-reduce:animate-none" />}
              Sign in
            </Button>
            {error && (
              <p role="alert" className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">
                {error}
              </p>
            )}
          </form>

          <section aria-labelledby="demo-users" className="mt-10 border-t border-line pt-8">
            <h2 id="demo-users" className="text-base font-semibold">
              Demo users
            </h2>
            <p className="mt-1 text-sm text-muted">
              Choose a person to sign in as them. Each one sees only what that role is allowed to see.
            </p>
            <div className="mt-5 grid gap-6 md:grid-cols-3 md:gap-4">
              {GROUPS.map((group) => (
                <div key={group.section} className="min-w-0">
                  <h3 className="flex items-center gap-2 text-sm font-medium">
                    <group.icon aria-hidden className="size-4 text-accent" />
                    {group.title}
                  </h3>
                  <ul className="mt-2 flex flex-col gap-1.5">
                    {DEMO_USERS.filter((user) => homeSection(user.role) === group.section).map((user) => {
                      const loading = busy === user.email
                      return (
                        <li key={user.id}>
                          <button
                            type="button"
                            disabled={busy !== null}
                            aria-busy={loading || undefined}
                            onClick={() => void signIn(user.email, DEMO_PASSWORD)}
                            className={cn(
                              'flex w-full items-center gap-2.5 rounded-md border border-line bg-surface px-2.5 py-2 text-left text-sm transition-colors hover:border-accent hover:bg-accent-soft disabled:cursor-not-allowed',
                              busy !== null && !loading && 'opacity-50',
                            )}
                          >
                            <span
                              aria-hidden
                              className="grid size-7 shrink-0 place-items-center rounded-full bg-sunken text-xs font-semibold text-muted"
                            >
                              {loading ? (
                                <LoaderCircle className="size-4 animate-spin motion-reduce:animate-none" />
                              ) : (
                                user.name[0]
                              )}
                            </span>
                            <span className="min-w-0">
                              <span className="block font-medium">{user.name}</span>
                              <span className="block truncate text-xs text-muted">{user.note}</span>
                            </span>
                          </button>
                        </li>
                      )
                    })}
                  </ul>
                </div>
              ))}
            </div>
          </section>
        </div>
      </main>
    </div>
  )
}
