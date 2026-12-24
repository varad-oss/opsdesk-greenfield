import { ArrowLeft, Building2, Headset, Hotel, LoaderCircle } from 'lucide-react'
import { type FormEvent, useEffect, useId, useRef, useState } from 'react'
import { Link, Navigate, useLocation, useSearchParams } from 'react-router'
import { ApiError } from '@/api/client'
import { DEMO_PASSWORD, DEMO_USERS } from '@/api/fixtures/iam/demo-users'
import { Avatar, Button, cn, Input, LogoMark } from '@/design'
import { useAuth } from './auth'
import { homeSection } from './routes'

type Section = 'agency' | 'ops' | 'supplier'

const GROUPS: { title: string; section: Section; icon: typeof Building2; about: string }[] = [
  {
    title: 'Travel agency',
    section: 'agency',
    icon: Building2,
    about: 'Raise an issue on a booking, ask the assistant, follow the replies.',
  },
  {
    title: 'TBO operations',
    section: 'ops',
    icon: Headset,
    about: 'Work the queues by deadline, investigate, approve and resolve.',
  },
  { title: 'Supplier', section: 'supplier', icon: Hotel, about: 'Answer the desk’s questions about a reservation.' },
]

const isSection = (value: string | null): value is Section => value === 'agency' || value === 'ops' || value === 'supplier'
const peopleIn = (section: Section) => DEMO_USERS.filter((user) => homeSection(user.role) === section)

export function LoginPage() {
  const { principal, login } = useAuth()
  const from = (useLocation().state as { from?: string } | null)?.from
  const ids = { email: useId(), password: useId(), emailError: useId(), passwordError: useId() }
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [shown, setShown] = useState(false)
  const [missing, setMissing] = useState({ email: false, password: false })
  const [error, setError] = useState<string | null>(null)
  const [demoTried, setDemoTried] = useState(false)
  const [busy, setBusy] = useState<string | null>(null)
  const [params] = useSearchParams()
  const asked = params.get('role')
  // "Sign in" on the homepage opens here with ?mode=account: the account form first, ready to type.
  const accountFirst = params.get('mode') === 'account'
  const emailField = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (accountFirst) emailField.current?.focus()
  }, [accountFirst])
  const [section, setSection] = useState<Section>(isSection(asked) ? asked : 'ops')
  const [personId, setPersonId] = useState(peopleIn(section)[0]!.id)
  const person = DEMO_USERS.find((user) => user.id === personId) ?? peopleIn(section)[0]!

  if (principal) {
    const home = `/${homeSection(principal.role)}`
    return <Navigate to={from?.startsWith(home) ? from : home} replace />
  }

  async function signIn(withEmail: string, withPassword: string, fromDemo = true) {
    setDemoTried(fromDemo)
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
    void signIn(email.trim(), password, false)
  }

  const formBusy = busy !== null && busy === email.trim()

  return (
    <div className="grid min-h-dvh lg:grid-cols-[20rem_1fr] xl:grid-cols-[28rem_1fr]">
      <aside className="flex flex-col bg-band px-6 py-6 text-on-band sm:px-10 lg:px-8 lg:py-10 xl:px-10">
        <Link
          to="/"
          className="inline-flex w-fit items-center gap-2 rounded-md text-sm text-on-band-muted hover:text-on-band focus-visible:outline-on-band"
        >
          <ArrowLeft aria-hidden className="size-4" />
          Back to OpsDesk home
        </Link>
        <div className="mt-8 flex items-center gap-2.5 lg:mt-auto">
          <LogoMark tone="band" className="size-8" />
          <span className="text-xl font-semibold tracking-tight">OpsDesk</span>
        </div>
        <p className="mt-4 max-w-sm text-2xl leading-snug font-semibold tracking-tight text-balance">
          One desk for every booking problem, from the agency’s first message to the supplier’s reply.
        </p>
        <p className="mt-8 text-xs text-on-band-muted lg:mt-auto">
          A demonstration with synthetic data: no real bookings, travellers, suppliers or payments.
        </p>
      </aside>

      <main className="flex justify-center px-5 py-10 sm:px-10 lg:items-center lg:py-12">
        <div className="w-full max-w-[40rem]">
          <h1 className="text-2xl font-[650] tracking-tight">Sign in</h1>
          <p className="mt-1 text-muted">
            {accountFirst
              ? 'Use your OpsDesk account, or try the demo as one of its people.'
              : 'Try the demo as one of its people, or use your OpsDesk account.'}
          </p>

          <div className="mt-8 grid gap-8">
            {accountFirst ? (
              <>
                <section aria-labelledby="own-account">
                  <h2 id="own-account" className="text-base font-semibold">
                    Your account
                  </h2>
                  <form onSubmit={submit} noValidate className="mt-3 grid gap-4 sm:max-w-sm">
                    <div className="grid gap-1.5">
                      <label htmlFor={ids.email} className="text-sm font-medium">
                        Email
                      </label>
                      <Input
                        ref={emailField}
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
                    <Button type="submit" variant="secondary" disabled={busy !== null}>
                      {formBusy && <LoaderCircle aria-hidden className="animate-spin motion-reduce:animate-none" />}
                      Sign in
                    </Button>
                    {error && !demoTried && (
                      <p role="alert" className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">
                        {error}
                      </p>
                    )}
                  </form>
                </section>
                <section aria-labelledby="demo-users" className="rounded-xl border border-line bg-surface p-5 shadow-raised sm:p-6">
                  <h2 id="demo-users" className="text-base font-semibold">
                    Try the demo
                  </h2>
                  <p className="mt-1 text-sm text-muted">Each person sees only what their role is allowed to see.</p>

                  <fieldset className="mt-5">
                    <legend className="text-sm font-medium">Who are you?</legend>
                    <div className="mt-2 grid grid-cols-3 gap-2">
                      {GROUPS.map((group) => (
                        <label
                          key={group.section}
                          className={cn(
                            'relative flex cursor-pointer flex-col gap-1 rounded-lg border p-2.5 text-sm sm:p-3 transition-colors duration-150 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-accent',
                            section === group.section
                              ? 'border-accent bg-accent-soft/60 ring-1 ring-accent'
                              : 'border-line hover:border-line-strong/60 hover:bg-sunken/60',
                          )}
                        >
                          <input
                            type="radio"
                            name="demo-role"
                            value={group.section}
                            checked={section === group.section}
                            onChange={() => {
                              setSection(group.section)
                              setPersonId(peopleIn(group.section)[0]!.id)
                            }}
                            className="sr-only"
                          />
                          <span className="flex flex-col gap-1 font-medium sm:flex-row sm:items-center sm:gap-2">
                            <group.icon aria-hidden className="size-4 shrink-0 text-accent" />
                            {group.title}
                          </span>
                          <span className="hidden text-meta text-muted sm:block">{group.about}</span>
                        </label>
                      ))}
                    </div>
                  </fieldset>

                  <fieldset className="mt-5">
                    <legend className="text-sm font-medium">Sign in as</legend>
                    <div className="mt-2 grid grid-cols-2 gap-1.5">
                      {peopleIn(section).map((user) => (
                        <label
                          key={user.id}
                          className={cn(
                            'flex cursor-pointer items-center gap-2.5 rounded-md border px-2.5 py-2 text-sm transition-colors duration-150 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-accent',
                            personId === user.id ? 'border-accent bg-accent-soft/60' : 'border-line hover:bg-sunken/60',
                          )}
                        >
                          <input
                            type="radio"
                            name="demo-person"
                            value={user.id}
                            checked={personId === user.id}
                            onChange={() => setPersonId(user.id)}
                            className="sr-only"
                          />
                          <Avatar name={user.name} className="max-sm:hidden" />
                          <span className="min-w-0">
                            <span className="block font-medium">{user.name}</span>
                            <span className="block truncate text-xs text-muted">{user.note}</span>
                          </span>
                        </label>
                      ))}
                    </div>
                  </fieldset>

                  <Button
                    size="lg"
                    className="mt-5 w-full sm:w-auto"
                    disabled={busy !== null}
                    aria-busy={busy === person.email || undefined}
                    onClick={() => void signIn(person.email, DEMO_PASSWORD)}
                  >
                    {busy === person.email && <LoaderCircle aria-hidden className="animate-spin motion-reduce:animate-none" />}
                    Enter demo as {person.name}
                  </Button>
                  {error && busy === null && demoTried && (
                    <p role="alert" className="mt-3 rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">
                      {error}
                    </p>
                  )}
                </section>

              </>
            ) : (
              <>
                <section aria-labelledby="demo-users" className="rounded-xl border border-line bg-surface p-5 shadow-raised sm:p-6">
                  <h2 id="demo-users" className="text-base font-semibold">
                    Try the demo
                  </h2>
                  <p className="mt-1 text-sm text-muted">Each person sees only what their role is allowed to see.</p>

                  <fieldset className="mt-5">
                    <legend className="text-sm font-medium">Who are you?</legend>
                    <div className="mt-2 grid grid-cols-3 gap-2">
                      {GROUPS.map((group) => (
                        <label
                          key={group.section}
                          className={cn(
                            'relative flex cursor-pointer flex-col gap-1 rounded-lg border p-2.5 text-sm sm:p-3 transition-colors duration-150 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-accent',
                            section === group.section
                              ? 'border-accent bg-accent-soft/60 ring-1 ring-accent'
                              : 'border-line hover:border-line-strong/60 hover:bg-sunken/60',
                          )}
                        >
                          <input
                            type="radio"
                            name="demo-role"
                            value={group.section}
                            checked={section === group.section}
                            onChange={() => {
                              setSection(group.section)
                              setPersonId(peopleIn(group.section)[0]!.id)
                            }}
                            className="sr-only"
                          />
                          <span className="flex flex-col gap-1 font-medium sm:flex-row sm:items-center sm:gap-2">
                            <group.icon aria-hidden className="size-4 shrink-0 text-accent" />
                            {group.title}
                          </span>
                          <span className="hidden text-meta text-muted sm:block">{group.about}</span>
                        </label>
                      ))}
                    </div>
                  </fieldset>

                  <fieldset className="mt-5">
                    <legend className="text-sm font-medium">Sign in as</legend>
                    <div className="mt-2 grid grid-cols-2 gap-1.5">
                      {peopleIn(section).map((user) => (
                        <label
                          key={user.id}
                          className={cn(
                            'flex cursor-pointer items-center gap-2.5 rounded-md border px-2.5 py-2 text-sm transition-colors duration-150 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-accent',
                            personId === user.id ? 'border-accent bg-accent-soft/60' : 'border-line hover:bg-sunken/60',
                          )}
                        >
                          <input
                            type="radio"
                            name="demo-person"
                            value={user.id}
                            checked={personId === user.id}
                            onChange={() => setPersonId(user.id)}
                            className="sr-only"
                          />
                          <Avatar name={user.name} className="max-sm:hidden" />
                          <span className="min-w-0">
                            <span className="block font-medium">{user.name}</span>
                            <span className="block truncate text-xs text-muted">{user.note}</span>
                          </span>
                        </label>
                      ))}
                    </div>
                  </fieldset>

                  <Button
                    size="lg"
                    className="mt-5 w-full sm:w-auto"
                    disabled={busy !== null}
                    aria-busy={busy === person.email || undefined}
                    onClick={() => void signIn(person.email, DEMO_PASSWORD)}
                  >
                    {busy === person.email && <LoaderCircle aria-hidden className="animate-spin motion-reduce:animate-none" />}
                    Enter demo as {person.name}
                  </Button>
                  {error && busy === null && demoTried && (
                    <p role="alert" className="mt-3 rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">
                      {error}
                    </p>
                  )}
                </section>

                <section aria-labelledby="own-account">
                  <h2 id="own-account" className="text-base font-semibold">
                    Your account
                  </h2>
                  <form onSubmit={submit} noValidate className="mt-3 grid gap-4 sm:max-w-sm">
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
                    <Button type="submit" variant="secondary" disabled={busy !== null}>
                      {formBusy && <LoaderCircle aria-hidden className="animate-spin motion-reduce:animate-none" />}
                      Sign in
                    </Button>
                    {error && !demoTried && (
                      <p role="alert" className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">
                        {error}
                      </p>
                    )}
                  </form>
                </section>
              </>
            )}
          </div>
        </div>
      </main>
    </div>
  )
}
