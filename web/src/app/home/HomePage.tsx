import { ArrowRight, Check, Menu, ShieldCheck, X } from 'lucide-react'
import { type CSSProperties, type ReactNode, type RefObject, useEffect, useId, useRef, useState } from 'react'
import { Link } from 'react-router'
import { DEMO_USERS } from '@/api/fixtures/iam/demo-users'
import { cn, LogoMark } from '@/design'
import { CAPABILITY_GROUPS, HERO_SHOT, PORTALS, SAFEGUARDS, SECTIONS, type Shot, SHOWCASE, STEPS } from './content'

const WRAP = 'mx-auto w-full max-w-6xl px-5 sm:px-8'
const ON_NAVY_FOCUS = 'focus-visible:outline-accent-on-navy'

const primaryCta =
  'inline-flex h-10 items-center justify-center rounded-md bg-accent px-4 text-sm font-medium whitespace-nowrap text-white transition-colors hover:bg-accent-strong'
const secondaryOnNavy =
  'inline-flex h-10 items-center justify-center rounded-md border border-navy-line px-4 text-sm font-medium whitespace-nowrap text-on-navy transition-colors hover:bg-navy-raised'

function Wordmark({ className, tone = 'navy' }: { className?: string; tone?: 'navy' | 'light' }) {
  return (
    <span className={cn('inline-flex items-center gap-2 text-base font-semibold tracking-tight', className)}>
      <LogoMark tone={tone} className="size-6" />
      OpsDesk
    </span>
  )
}

function SiteHeader() {
  const [open, setOpen] = useState(false)
  const menuId = useId()
  const toggle = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      setOpen(false)
      toggle.current?.focus()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open])

  return (
    <header className="sticky top-0 z-40 border-b border-navy-line bg-navy text-on-navy">
      <div className={cn(WRAP, 'flex h-16 items-center gap-6')}>
        <Link to="/" className={cn('rounded', ON_NAVY_FOCUS)} aria-label="OpsDesk home">
          <Wordmark />
        </Link>
        <nav aria-label="Main" className="hidden md:block">
          <ul className="flex gap-1">
            {SECTIONS.map((section) => (
              <li key={section.id}>
                <a
                  href={`#${section.id}`}
                  className={cn('rounded-md px-3 py-2 text-sm text-on-navy-muted hover:text-on-navy', ON_NAVY_FOCUS)}
                >
                  {section.label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <Link
            to="/login?mode=account"
            className={cn('hidden rounded-md px-3 py-2 text-sm font-medium hover:text-accent-on-navy sm:inline-flex', ON_NAVY_FOCUS)}
          >
            Sign in
          </Link>
          <Link to="/login" className={cn(primaryCta, 'h-9', ON_NAVY_FOCUS)}>
            Explore the demo
          </Link>
          <button
            ref={toggle}
            type="button"
            aria-expanded={open}
            aria-controls={menuId}
            onClick={() => setOpen((value) => !value)}
            className={cn('grid size-9 place-items-center rounded-md hover:bg-navy-raised md:hidden', ON_NAVY_FOCUS)}
          >
            {open ? <X aria-hidden className="size-5" /> : <Menu aria-hidden className="size-5" />}
            <span className="sr-only">Menu</span>
          </button>
        </div>
      </div>
      <nav id={menuId} aria-label="Site" hidden={!open} className="border-t border-navy-line md:hidden">
        <ul className={cn(WRAP, 'grid gap-1 py-3')}>
          {SECTIONS.map((section) => (
            <li key={section.id}>
              <a
                href={`#${section.id}`}
                onClick={() => setOpen(false)}
                className={cn('block rounded-md px-3 py-2.5 text-on-navy hover:bg-navy-raised', ON_NAVY_FOCUS)}
              >
                {section.label}
              </a>
            </li>
          ))}
          <li className="mt-1 border-t border-navy-line pt-2">
            <Link to="/login?mode=account" className={cn('block rounded-md px-3 py-2.5 text-on-navy hover:bg-navy-raised', ON_NAVY_FOCUS)}>
              Sign in
            </Link>
          </li>
        </ul>
      </nav>
    </header>
  )
}

function Screenshot({ shot, className }: { shot: Shot; className?: string }) {
  return (
    <figure data-reveal="frame" className={className}>
      <div className="overflow-hidden rounded-xl border border-line bg-surface shadow-raised">
        <img
          src={shot.src}
          width={shot.width}
          height={shot.height}
          alt={shot.alt}
          loading="lazy"
          decoding="async"
          className="block h-auto w-full"
        />
      </div>
      <figcaption className="mt-2.5 text-xs text-muted">{shot.caption}</figcaption>
    </figure>
  )
}

function SectionHeading({ id, title, children }: { id: string; title: string; children?: ReactNode }) {
  return (
    <div className="max-w-2xl">
      <h2 id={id} className="scroll-mt-24 text-2xl font-semibold tracking-tight text-balance sm:text-3xl">
        {title}
      </h2>
      {children && <p className="mt-3 text-base/7 text-muted">{children}</p>}
    </div>
  )
}

function Hero() {
  return (
    <section aria-labelledby="hero-title" className="relative isolate overflow-hidden bg-navy text-on-navy">
      <HeroBackdrop />
      <div className={cn(WRAP, 'py-16 sm:py-20 lg:pt-24 lg:pb-28')}>
        {/* The headline runs the full width in two lines; the pitch and the product sit under it. */}
        <h1
          id="hero-title"
          className="max-w-5xl text-4xl/[1.06] font-bold tracking-[-0.035em] text-balance sm:text-5xl/[1.04] xl:text-6xl/[1.02]"
        >
          <span className="hero-rise block">Travel operations, resolved&nbsp;—</span>{' '}
          <span className="hero-rise block bg-linear-to-r from-on-navy via-accent-on-navy to-accent-on-navy bg-clip-text pb-1 text-transparent [--reveal-order:1]">
            not just ticketed.
          </span>
        </h1>
        <div className="mt-10 grid items-start gap-14 lg:mt-14 lg:grid-cols-12 lg:gap-10">
          <div className="lg:col-span-5">
            <p className="hero-rise max-w-xl text-xl/8 text-on-navy-muted [--reveal-order:2]">
              One desk where agencies raise booking problems, TBO operations works them by deadline, hotels reply, and an
              assistant proposes fixes that people approve.
            </p>
            <div className="hero-rise mt-9 flex flex-wrap gap-3 [--reveal-order:3]">
              <Link to="/login" className={cn(primaryCta, 'h-12 px-6 text-base shadow-overlay', ON_NAVY_FOCUS)}>
                Explore the demo
                <ArrowRight aria-hidden className="ml-2 size-4" />
              </Link>
              <a href="#how-it-works" className={cn(secondaryOnNavy, 'h-12 px-6 text-base', ON_NAVY_FOCUS)}>
                See how it works
              </a>
            </div>
            <DemoPeople />
          </div>
          <HeroShot />
        </div>
      </div>
    </section>
  )
}

/** Faint flight routes between the cities in the demo world, drawn once on load. Decorative. */
function HeroBackdrop() {
  const routes = [
    'M-60 18 C 300 -16, 700 -10, 1100 22',
    'M1100 22 C 1240 34, 1340 70, 1390 120',
    'M760 660 C 880 520, 1060 470, 1290 520',
    'M1290 520 C 1380 450, 1440 380, 1520 360',
  ]
  const cities = [
    [1390, 120],
    [1290, 520],
  ]
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 -z-10">
      <div className="absolute -top-40 right-[-10rem] size-[44rem] rounded-full bg-accent/35 blur-3xl" />
      <div className="absolute -bottom-56 left-[-12rem] size-[36rem] rounded-full bg-accent/15 blur-3xl" />
      <svg viewBox="0 0 1440 640" preserveAspectRatio="xMidYMid slice" className="absolute inset-0 size-full text-accent-on-navy">
        {routes.map((d, i) => (
          <path
            key={d}
            d={d}
            pathLength={1}
            fill="none"
            stroke="currentColor"
            strokeOpacity={0.16}
            strokeWidth={1.5}
            strokeDasharray="1"
            className="hero-route"
            style={{ '--reveal-order': i } as CSSProperties}
          />
        ))}
        {cities.map(([x, y], i) => (
          <g key={i} className="fill-accent-on-navy">
            <circle cx={x} cy={y} r={3} fillOpacity={0.55} />
            <circle cx={x} cy={y} r={3} fillOpacity={0.5} className="hero-pulse" style={{ animationDelay: `${i * 0.7}s` }} />
          </g>
        ))}
      </svg>
      <div className="absolute inset-x-0 bottom-0 h-24 bg-linear-to-t from-navy to-transparent" />
    </div>
  )
}

/** Who you can be in the demo: one face per kind of user, then the count. */
function DemoPeople() {
  const faces = ['Priya', 'Vikram', 'Anita', 'Wei', 'Azure Creek']
    .map((name) => DEMO_USERS.find((user) => user.name === name))
    .filter((user) => user !== undefined)
  return (
    <div className="hero-rise mt-8 flex items-center gap-4 [--reveal-order:4]">
      <ul aria-hidden className="flex -space-x-2.5">
        {faces.map((user) => (
          <li
            key={user.id}
            className="grid size-9 place-items-center rounded-full border-2 border-navy bg-navy-raised text-sm font-semibold text-accent-on-navy"
          >
            {user.name[0]}
          </li>
        ))}
      </ul>
      <p className="text-sm/5 text-on-navy-muted">
        <span className="font-medium text-on-navy">{DEMO_USERS.length} demo users</span> across agencies, operations and
        hotels.
        <br />
        No account needed.
      </p>
    </div>
  )
}

/**
 * The product at a size you can read: the top-left of the ticket workspace, cropped instead of
 * shrunk, in a frame that bleeds off the right edge on wide screens.
 */
function HeroShot() {
  return (
    <figure className="hero-rise relative lg:col-span-7 lg:-mr-24 xl:-mr-40 [--reveal-order:2]">
      <div className="overflow-hidden rounded-xl border border-navy-line bg-surface shadow-overlay ring-1 ring-black/5">
        <div className="flex h-8 items-center gap-1.5 border-b border-line bg-sunken px-3" aria-hidden>
          <span className="size-2.5 rounded-full bg-line-strong/40" />
          <span className="size-2.5 rounded-full bg-line-strong/40" />
          <span className="size-2.5 rounded-full bg-line-strong/40" />
        </div>
        <div className="aspect-[4/3] overflow-hidden sm:aspect-[16/11]">
          <img
            src={HERO_SHOT.src}
            width={HERO_SHOT.width}
            height={HERO_SHOT.height}
            alt={HERO_SHOT.alt}
            loading="eager"
            fetchPriority="high"
            decoding="async"
            className="-ml-[30%] block h-auto w-[240%] max-w-none sm:ml-0 sm:w-[150%] xl:w-[135%]"
          />
        </div>
      </div>
      <ApprovalCard />
      <figcaption className="mt-3 text-xs text-on-navy-muted sm:pl-[22rem]">{HERO_SHOT.caption}</figcaption>
    </figure>
  )
}

/**
 * The moment the product is built around, laid over the screenshot: the agency approving one exact
 * quote. A picture of the real consent card (same seed values), so it is hidden from screen readers.
 */
function ApprovalCard() {
  return (
    <div
      aria-hidden
      className="hero-rise absolute -bottom-12 left-5 hidden w-[19rem] rounded-xl border border-warning-line bg-surface p-4 text-ink shadow-overlay sm:block [--reveal-order:5]"
    >
      <div className="flex items-start gap-2">
        <ShieldCheck className="mt-0.5 size-4 shrink-0 text-warning" />
        <p className="text-sm font-semibold">Approve this change: cancel booking</p>
      </div>
      <p className="mt-1 text-xs text-muted">TBOH-418230 · Azure Creek Hotel, Dubai</p>
      <div className="mt-3 grid grid-cols-2 gap-3 rounded-lg bg-sunken px-3 py-2.5">
        <div>
          <p className="text-xs text-muted">Charge</p>
          <p className="text-base font-semibold tabular-nums">₹18,400</p>
        </div>
        <div>
          <p className="text-xs text-muted">Refund on approval</p>
          <p className="text-base font-semibold text-success tabular-nums">₹36,800</p>
        </div>
      </div>
      <div className="mt-3 flex gap-2 text-sm font-medium">
        <span className="inline-flex h-8 items-center gap-1.5 rounded-md bg-accent px-3 text-white">
          <Check className="size-4" />
          Approve
        </span>
        <span className="inline-flex h-8 items-center rounded-md border border-line px-3">Decline</span>
      </div>
    </div>
  )
}

function Product() {
  return (
    <>
      <section aria-labelledby="product" className="py-20 sm:py-28">
        <div className={WRAP}>
          <div data-reveal>
            <SectionHeading id="product" title="Three portals around one ticket">
              Each booking problem becomes one ticket. Agencies, TBO operations staff and hotels work on it from their
              own portal, and each sees only what is theirs.
            </SectionHeading>
          </div>
          <ul className="mt-12 grid gap-5 md:grid-cols-3">
            {PORTALS.map(({ icon: Icon, name, who, text }, index) => (
              <li key={name} data-reveal style={order(index)}>
                <div className="h-full rounded-2xl border border-line bg-surface p-6 shadow-raised transition-[translate,box-shadow] duration-300 hover:-translate-y-1 hover:shadow-overlay">
                  <span className="grid size-11 place-items-center rounded-xl bg-navy text-accent-on-navy">
                    <Icon aria-hidden className="size-5" />
                  </span>
                  <h3 className="mt-5 text-xl font-semibold tracking-tight">{name}</h3>
                  <p className="mt-1 text-sm text-muted">{who}</p>
                  <p className="mt-4 border-t border-line pt-4 text-sm/6 text-ink">{text}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>
      </section>

      {SHOWCASE.map((item, index) => (
        <section
          key={item.title}
          aria-label={item.title}
          className={cn('py-20 sm:py-24', index % 2 === 0 ? 'border-y border-line bg-surface' : 'bg-canvas')}
        >
          <div className={WRAP}>
            {item.shot.width >= 1500 ? (
              <article>
                <div data-reveal className="grid gap-3 lg:grid-cols-12 lg:gap-12">
                  <h3 className="text-2xl font-semibold tracking-tight lg:col-span-4">{item.title}</h3>
                  <p className="max-w-2xl text-base/7 text-muted lg:col-span-8">{item.text}</p>
                </div>
                <Screenshot shot={item.shot} className="mt-10" />
              </article>
            ) : (
              <article className="grid items-center gap-10 lg:grid-cols-12 lg:gap-14">
                <div data-reveal className={cn('lg:col-span-5', index % 4 === 3 && 'lg:order-last')}>
                  <h3 className="text-2xl font-semibold tracking-tight">{item.title}</h3>
                  <p className="mt-3 text-base/7 text-muted">{item.text}</p>
                </div>
                <Screenshot shot={item.shot} className="mx-auto w-full max-w-2xl lg:col-span-7" />
              </article>
            )}
          </div>
        </section>
      ))}
    </>
  )
}

/** The six capabilities that matter most to a judge or a new user; the rest are named in one line. */
const HEADLINE = ['Triage and queues', 'Due times', 'Assistant for agencies', 'Copilot for staff', 'Approvals', 'Insights']

function Capabilities() {
  const all = CAPABILITY_GROUPS.flatMap((group) => group.items)
  const shown = HEADLINE.map((title) => all.find((item) => item.title === title)).filter((item) => item !== undefined)
  const rest = all.filter((item) => !HEADLINE.includes(item.title))
  return (
    <section aria-labelledby="capabilities" className="border-y border-line bg-surface py-20 sm:py-28">
      <div className={WRAP}>
        <div data-reveal>
        <SectionHeading id="capabilities" title="What is in the demo today">
          Every item below is a working screen or service in this build. Bookings, payments and travel alerts come from a
          simulated provider.
        </SectionHeading>
        </div>
        <ul className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {shown.map(({ icon: Icon, title, text }, index) => (
            <li key={title} data-reveal style={order(index % 3)}>
              <div className="h-full rounded-2xl border border-line bg-canvas p-6 transition-colors duration-300 hover:border-accent/40 hover:bg-accent-soft/40">
                <span className="grid size-10 place-items-center rounded-lg bg-accent-soft text-accent-strong">
                  <Icon aria-hidden className="size-5" />
                </span>
                <h3 className="mt-4 font-semibold">{title}</h3>
                <p className="mt-1.5 text-sm/6 text-muted">{text}</p>
              </div>
            </li>
          ))}
        </ul>
        <p className="mt-12 max-w-3xl border-t border-line pt-6 text-sm/6 text-muted">
          <span className="font-medium text-ink">Also in the demo:</span>{' '}
          {rest.map((item) => item.title.toLowerCase()).join(', ').replace(/^./, (c) => c.toUpperCase())}.
        </p>
      </div>
    </section>
  )
}

function HowItWorks() {
  return (
    <section aria-labelledby="how-it-works" className="py-20 sm:py-28">
      <div className={cn(WRAP, 'grid gap-12 lg:grid-cols-12')}>
        <div className="lg:col-span-4">
          <div data-reveal className="lg:sticky lg:top-28">
            <SectionHeading id="how-it-works" title="From a booking problem to a verified fix">
              The same seven steps run whether a person or the assistant does the work. People decide at the points where
              money or a booking changes.
            </SectionHeading>
          </div>
        </div>
        <ol className="relative lg:col-span-8">
          <span aria-hidden className="absolute top-5 bottom-5 left-5 w-px -translate-x-1/2 bg-line" />
          <span aria-hidden className="steps-progress absolute top-5 bottom-5 left-5 w-0.5 -translate-x-1/2 rounded-full bg-accent" />
          {STEPS.map((step, index) => (
            <li key={step.title} data-reveal className="relative grid grid-cols-[2.5rem_1fr] gap-4 pb-9 last:pb-0">
              <span
                aria-hidden
                className="relative grid size-10 place-items-center rounded-full border border-line bg-surface text-sm font-semibold text-accent shadow-raised tabular-nums"
              >
                {index + 1}
              </span>
              <div className="pt-2">
                <h3 className="font-semibold">{step.title}</h3>
                <p className="mt-1.5 text-sm/6 text-muted">{step.text}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}

function Security() {
  return (
    <section aria-labelledby="security" className="bg-navy py-20 text-on-navy sm:py-28">
      <div className={WRAP}>
        <div className="max-w-2xl">
          <h2 id="security" className="scroll-mt-24 text-2xl font-semibold tracking-tight text-balance sm:text-3xl">
            Safeguards built into the workflow
          </h2>
          <p className="mt-3 text-base/7 text-on-navy-muted">
            The assistant uses the same tools and checks as staff. It cannot move money or change a booking on its own.
          </p>
        </div>
        <dl className="mt-12 border-t border-navy-line">
          {SAFEGUARDS.map((item) => (
            <div key={item.title} data-reveal className="grid gap-2 border-b border-navy-line py-6 md:grid-cols-12 md:gap-12">
              <dt className="font-semibold text-accent-on-navy md:col-span-4">{item.title}</dt>
              <dd className="text-sm/6 text-on-navy-muted md:col-span-8 md:text-base/7">{item.text}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-8 max-w-3xl text-sm/6 text-on-navy-muted">
          This is a hackathon build with synthetic data. The booking provider, payments, flight status and advisories are
          simulated, no real TBO system is connected, and it makes no compliance or certification claims.
        </p>
      </div>
    </section>
  )
}

function ClosingCta() {
  return (
    <section aria-labelledby="try-it" className="py-20 sm:py-24">
      <div className={WRAP}>
        <div
          data-reveal
          className="relative isolate overflow-hidden rounded-3xl bg-accent px-6 py-12 text-white shadow-overlay sm:px-12 sm:py-14"
        >
          <div aria-hidden className="absolute -top-24 -right-24 -z-10 size-80 rounded-full bg-accent-on-navy/30 blur-3xl" />
          <div className="flex flex-col gap-8 md:flex-row md:items-end md:justify-between">
            <div className="max-w-xl">
              <h2 id="try-it" className="text-3xl font-semibold tracking-tight text-balance">
                Try it as an agency, an operations lead or a hotel
              </h2>
              <p className="mt-3 text-base/7 text-white/85">
                Pick a demo user on the sign-in page. Each role opens its own portal with synthetic bookings and tickets.
              </p>
            </div>
            <div className="flex flex-wrap gap-3">
              <Link
                to="/login"
                className="inline-flex h-12 items-center justify-center rounded-md bg-white px-6 text-base font-medium whitespace-nowrap text-accent-strong transition-colors hover:bg-accent-soft focus-visible:outline-white"
              >
                Explore the demo
                <ArrowRight aria-hidden className="ml-2 size-4" />
              </Link>
              <Link
                to="/login?mode=account"
                className="inline-flex h-12 items-center justify-center rounded-md border border-white/40 px-6 text-base font-medium whitespace-nowrap text-white transition-colors hover:bg-white/10 focus-visible:outline-white"
              >
                Sign in
              </Link>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}

function SiteFooter() {
  return (
    <footer className="border-t border-line bg-surface">
      <div className={cn(WRAP, 'grid gap-10 py-12 md:grid-cols-[1fr_auto]')}>
        <div className="max-w-md">
          <Wordmark className="text-ink" tone="light" />
          <p className="mt-3 text-sm/6 text-muted">
            A booking-centred operations desk for travel agencies, TBO operations teams and hotels.
          </p>
        </div>
        <nav aria-label="Footer">
          <ul className="grid grid-cols-2 gap-x-10 gap-y-2 text-sm">
            {SECTIONS.map((section) => (
              <li key={section.id}>
                <a href={`#${section.id}`} className="text-muted hover:text-ink">
                  {section.label}
                </a>
              </li>
            ))}
            <li>
              <Link to="/login?mode=account" className="text-muted hover:text-ink">
                Sign in
              </Link>
            </li>
          </ul>
        </nav>
      </div>
      <div className="border-t border-line">
        <div className={cn(WRAP, 'flex flex-col gap-1 py-6 text-xs text-muted sm:flex-row sm:flex-wrap sm:gap-x-6')}>
          <p>Demo with synthetic data — no real bookings, travellers or payments.</p>
          <p>Built for TBO VoyageHack 4.0.</p>
          <p className="sm:ml-auto">© 2026 OpsDesk team. All rights reserved.</p>
        </div>
      </div>
    </footer>
  )
}

/** Stagger for items in a row: each waits a little longer than the one before. */
const order = (index: number) => ({ '--reveal-order': index }) as CSSProperties

/**
 * Shows each [data-reveal] element as it scrolls into view. Until this runs, and for people who ask
 * for reduced motion, everything is simply visible: the CSS only hides inside [data-reveal-root].
 */
function useScrollReveal(root: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const element = root.current
    if (!element || typeof IntersectionObserver === 'undefined') return
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue
          entry.target.setAttribute('data-shown', '')
          observer.unobserve(entry.target)
        }
      },
      { rootMargin: '0px 0px -8% 0px', threshold: 0.12 },
    )
    element.querySelectorAll('[data-reveal]').forEach((target) => observer.observe(target))
    element.setAttribute('data-reveal-root', '')
    return () => {
      observer.disconnect()
      element.removeAttribute('data-reveal-root')
    }
  }, [root])
}

/** The public page at `/` for signed-out visitors. Signed-in users are sent to their own section instead. */
export function HomePage() {
  const main = useRef<HTMLElement>(null)
  useScrollReveal(main)
  return (
    <div className="min-h-dvh bg-canvas text-ink">
      <title>OpsDesk · Booking operations desk for TBO</title>
      <meta
        name="description"
        content="OpsDesk is a booking-centred operations desk for TBO: agencies raise booking problems, operations teams triage them against deadlines, hotels reply, and an AI assistant proposes fixes people approve."
      />
      <a
        href="#main"
        className="sr-only z-50 rounded-md bg-surface text-sm font-medium text-ink shadow focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:px-4 focus:py-2"
      >
        Skip to content
      </a>
      <SiteHeader />
      <main ref={main} id="main" tabIndex={-1} className="outline-none">
        <Hero />
        <Product />
        <Capabilities />
        <HowItWorks />
        <Security />
        <ClosingCta />
      </main>
      <SiteFooter />
    </div>
  )
}
