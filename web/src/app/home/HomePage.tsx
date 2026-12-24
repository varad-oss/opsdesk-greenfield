import { ArrowRight, Check, Lock, Menu, ShieldCheck, X } from 'lucide-react'
import { type CSSProperties, type ReactNode, type Ref, type RefObject, useEffect, useId, useRef, useState } from 'react'
import { Link } from 'react-router'
import { DEMO_USERS } from '@/api/fixtures/iam/demo-users'
import { cn, LogoMark } from '@/design'
import { CAPABILITY_GROUPS, HERO_SHOT, PORTALS, SAFEGUARDS, SECTIONS, type Shot, SHOWCASE, STEPS } from './content'

const WRAP = 'mx-auto w-full max-w-6xl px-5 sm:px-8'
const ON_BAND_FOCUS = 'focus-visible:outline-on-band'

const primaryCta =
  'inline-flex h-10 items-center justify-center rounded-md bg-accent px-4 text-sm font-medium whitespace-nowrap text-white transition-colors hover:bg-accent-strong'
/** The header's call to action: white on the blue bar, so it stays the brightest thing in it. */
const bandCta =
  'inline-flex h-9 items-center justify-center rounded-md bg-white px-4 text-sm font-semibold whitespace-nowrap text-accent-strong shadow-raised transition-colors hover:bg-accent-soft'
const secondaryCta =
  'inline-flex h-10 items-center justify-center rounded-md border border-line-strong/60 bg-surface px-4 text-sm font-medium whitespace-nowrap text-ink transition-colors hover:border-line-strong hover:bg-sunken'

function Wordmark({ className, tone }: { className?: string; tone?: 'band' | 'light' }) {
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
    <header className="sticky top-0 z-40 border-b border-band-line bg-band text-on-band shadow-overlay">
      <div className={cn(WRAP, 'flex h-16 items-center gap-6')}>
        <Link to="/" className={cn('rounded', ON_BAND_FOCUS)} aria-label="OpsDesk home">
          <Wordmark tone="band" />
        </Link>
        <nav aria-label="Main" className="hidden md:block">
          <ul className="flex gap-1">
            {SECTIONS.map((section) => (
              <li key={section.id}>
                <a
                  href={`#${section.id}`}
                  className={cn(
                    'rounded-md px-3 py-2 text-sm text-on-band-muted transition-colors hover:bg-white/10 hover:text-on-band',
                    ON_BAND_FOCUS,
                  )}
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
            className={cn('hidden rounded-md px-3 py-2 text-sm font-medium transition-colors hover:bg-white/10 sm:inline-flex', ON_BAND_FOCUS)}
          >
            Sign in
          </Link>
          <Link to="/login" className={cn(bandCta, ON_BAND_FOCUS)}>
            Explore the demo
          </Link>
          <button
            ref={toggle}
            type="button"
            aria-expanded={open}
            aria-controls={menuId}
            onClick={() => setOpen((value) => !value)}
            className={cn('grid size-9 place-items-center rounded-md hover:bg-white/10 md:hidden', ON_BAND_FOCUS)}
          >
            {open ? <X aria-hidden className="size-5" /> : <Menu aria-hidden className="size-5" />}
            <span className="sr-only">Menu</span>
          </button>
        </div>
      </div>
      <nav id={menuId} aria-label="Site" hidden={!open} className="border-t border-band-line md:hidden">
        <ul className={cn(WRAP, 'grid gap-1 py-3')}>
          {SECTIONS.map((section) => (
            <li key={section.id}>
              <a
                href={`#${section.id}`}
                onClick={() => setOpen(false)}
                className={cn('block rounded-md px-3 py-2.5 hover:bg-white/10', ON_BAND_FOCUS)}
              >
                {section.label}
              </a>
            </li>
          ))}
          <li className="mt-1 border-t border-band-line pt-2">
            <Link to="/login?mode=account" className={cn('block rounded-md px-3 py-2.5 hover:bg-white/10', ON_BAND_FOCUS)}>
              Sign in
            </Link>
          </li>
        </ul>
      </nav>
    </header>
  )
}

/** TBO's three colours, each with one meaning: agencies orange, TBO operations blue, hotels charcoal. */
const TONES = {
  blue: 'bg-accent',
  orange: 'bg-brand-orange',
  charcoal: 'bg-ink',
} as const
type Tone = keyof typeof TONES

/** A product screenshot in a browser window, with a live card showing what is happening on that screen. */
function Screenshot({ shot, path, live, className }: { shot: Shot; path: string; live?: ReactNode; className?: string }) {
  return (
    <figure data-reveal="frame" className={className}>
      <div className="relative">
        <div className="overflow-hidden rounded-xl border border-line bg-surface shadow-overlay">
          <div aria-hidden className="flex h-9 items-center gap-3 border-b border-line bg-sunken px-3">
            <span className="flex gap-1.5">
              <span className="size-2.5 rounded-full bg-line-strong/40" />
              <span className="size-2.5 rounded-full bg-line-strong/40" />
              <span className="size-2.5 rounded-full bg-line-strong/40" />
            </span>
            <span className="mx-auto flex h-6 w-full max-w-xs items-center justify-center gap-1.5 rounded-md bg-surface px-2 text-xs text-muted">
              <Lock className="size-3" />
              opsdesk{path}
            </span>
            <span className="w-10" />
          </div>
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
        {live}
      </div>
      <figcaption className={cn('mt-3 text-xs text-muted', live && 'sm:mt-10')}>{shot.caption}</figcaption>
    </figure>
  )
}

/**
 * A tick every `ms` while the element is on screen. It stays at 0 without IntersectionObserver and
 * for people who ask for reduced motion, so the card then shows one still moment.
 */
function useTick(target: RefObject<HTMLElement | null>, ms: number) {
  const [tick, setTick] = useState(0)
  useEffect(() => {
    const element = target.current
    if (!element || typeof IntersectionObserver === 'undefined') return
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
    let timer: number | undefined
    const observer = new IntersectionObserver(([entry]) => {
      window.clearInterval(timer)
      if (entry?.isIntersecting) timer = window.setInterval(() => setTick((value) => value + 1), ms)
    })
    observer.observe(element)
    return () => {
      observer.disconnect()
      window.clearInterval(timer)
    }
  }, [target, ms])
  return tick
}

/** The floating card over a screenshot. A picture of the product moving, so screen readers skip it. */
function LiveCard({ title, ref, children }: { title: string; ref?: Ref<HTMLDivElement>; children: ReactNode }) {
  return (
    <div
      ref={ref}
      aria-hidden
      className="live-card absolute -right-3 -bottom-8 hidden w-[17.5rem] rounded-xl border border-line bg-surface p-4 text-ink shadow-overlay sm:block lg:-right-6"
    >
      <p className="flex items-center gap-2 text-xs font-medium text-muted">
        <span className="relative flex size-2">
          <span className="absolute inset-0 rounded-full bg-success opacity-75 motion-safe:animate-ping" />
          <span className="relative size-2 rounded-full bg-success" />
        </span>
        {title}
      </p>
      <div className="mt-2.5">{children}</div>
    </div>
  )
}

const SOURCES = [
  'Booking TBOH-418230',
  'Azure Creek cancellation terms',
  'Flight SI 421 status',
  'Dubai airspace advisory',
  'Refund rules, 1 night tier',
  'Earlier tickets on this booking',
]

function AssistantLive() {
  const ref = useRef<HTMLDivElement>(null)
  const tick = useTick(ref, 1700)
  return (
    <LiveCard ref={ref} title="Assistant investigating">
      <p className="text-xs text-muted">Checking</p>
      <p key={tick} className="live-swap truncate text-sm font-semibold">
        {SOURCES[tick % SOURCES.length]}
      </p>
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-sunken">
        <div className="live-sweep h-full w-1/3 rounded-full bg-accent" />
      </div>
      <p className="mt-2 text-xs text-muted tabular-nums">{18 + (tick % 7)} of 24 sources checked</p>
    </LiveCard>
  )
}

const QUOTE_SECONDS = 15 * 60

function ConsentLive() {
  const ref = useRef<HTMLDivElement>(null)
  const left = QUOTE_SECONDS - 8 - (useTick(ref, 1000) % (QUOTE_SECONDS - 8))
  const clock = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`
  return (
    <LiveCard ref={ref} title="Waiting for the agency">
      <p className="text-xs text-muted">This quote holds for</p>
      <p className="text-2xl font-semibold tracking-tight tabular-nums">{clock}</p>
      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-sunken">
        <div
          className="h-full rounded-full bg-brand-orange transition-[width] duration-1000 ease-linear"
          style={{ width: `${(left / QUOTE_SECONDS) * 100}%` }}
        />
      </div>
      <p className="mt-2 text-xs text-muted">After that the price is checked again.</p>
    </LiveCard>
  )
}

function QueueLive() {
  const ref = useRef<HTMLDivElement>(null)
  const due = 4 * 3600 + 58 * 60 + 12 - (useTick(ref, 1000) % 3600)
  const parts = [Math.floor(due / 3600), Math.floor((due % 3600) / 60), due % 60]
  return (
    <LiveCard ref={ref} title="OD-10996 · Dubai overbooking">
      <p className="text-xs text-muted">Resolution due in</p>
      <p className="text-2xl font-semibold tracking-tight tabular-nums">
        {parts[0]}h {String(parts[1]).padStart(2, '0')}m {String(parts[2]).padStart(2, '0')}s
      </p>
      <p className="mt-2 flex items-center gap-2 text-xs text-muted">
        <span className="rounded-full border border-warning-line bg-warning-soft px-2 py-0.5 font-medium text-ink">At risk</span>
        First in the queue, ahead of 3 others
      </p>
    </LiveCard>
  )
}

function HotelLive() {
  return (
    <LiveCard title="Supplier portal">
      <p className="text-sm font-semibold">Azure Creek Hotel</p>
      <p className="mt-1 flex items-center gap-2 text-sm text-muted">
        is replying
        <span className="flex gap-1">
          {[0, 1, 2].map((i) => (
            <span key={i} className="typing-dot size-1.5 rounded-full bg-muted" style={order(i)} />
          ))}
        </span>
      </p>
      <p className="mt-2 text-xs text-muted">Operations asked for a room for tonight, 2 minutes ago.</p>
    </LiveCard>
  )
}

/** Where each showcase screenshot was taken, and what moves on it. Keyed by the showcase title. */
const SHOWCASE_LIVE: Record<string, { path: string; live: ReactNode }> = {
  'The assistant shows its working': { path: '/agency/assist', live: <AssistantLive /> },
  'Nothing changes without consent': { path: '/agency/assist', live: <ConsentLive /> },
  'Work the queue by deadline': { path: '/ops/at-risk', live: <QueueLive /> },
  'Hotels reply in their own portal': { path: '/supplier/threads', live: <HotelLive /> },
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
    <section aria-labelledby="hero-title" className="relative isolate overflow-hidden bg-linear-to-b from-surface to-canvas">
      <HeroBackdrop />
      <div className={cn(WRAP, 'py-16 sm:py-20 lg:pt-24 lg:pb-28')}>
        {/* The headline runs the full width in two lines; the pitch and the product sit under it. */}
        <h1
          id="hero-title"
          className="max-w-5xl text-4xl/[1.06] font-bold tracking-[-0.035em] text-balance sm:text-5xl/[1.04] xl:text-6xl/[1.02]"
        >
          <span className="hero-rise block">Travel operations, resolved&nbsp;—</span>{' '}
          <span className="hero-rise block pb-1 text-brand-blue [--reveal-order:1]">
            not just ticketed<span className="text-brand-orange">.</span>
          </span>
        </h1>
        <div className="mt-10 grid items-start gap-14 lg:mt-14 lg:grid-cols-12 lg:gap-10">
          <div className="lg:col-span-5">
            <p className="hero-rise max-w-xl text-xl/8 text-muted [--reveal-order:2]">
              One desk where agencies raise booking problems, TBO operations works them by deadline, hotels reply, and an
              assistant proposes fixes that people approve.
            </p>
            <div className="hero-rise mt-9 flex flex-wrap gap-3 [--reveal-order:3]">
              <Link to="/login" className={cn(primaryCta, 'h-12 px-6 text-base shadow-overlay')}>
                Explore the demo
                <ArrowRight aria-hidden className="ml-2 size-4" />
              </Link>
              <a href="#how-it-works" className={cn(secondaryCta, 'h-12 px-6 text-base')}>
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
      <div className="absolute -top-40 right-[-10rem] size-[44rem] rounded-full bg-brand-blue/15 blur-3xl" />
      <div className="absolute -bottom-56 left-[-12rem] size-[36rem] rounded-full bg-brand-orange/10 blur-3xl" />
      <svg viewBox="0 0 1440 640" preserveAspectRatio="xMidYMid slice" className="absolute inset-0 size-full text-brand-blue">
        {routes.map((d, i) => (
          <path
            key={d}
            d={d}
            pathLength={1}
            fill="none"
            stroke="currentColor"
            strokeOpacity={0.3}
            strokeWidth={1.5}
            strokeDasharray="1"
            className="hero-route"
            style={{ '--reveal-order': i } as CSSProperties}
          />
        ))}
        {cities.map(([x, y], i) => (
          <g key={i} className="fill-brand-orange">
            <circle cx={x} cy={y} r={3} fillOpacity={0.9} />
            <circle cx={x} cy={y} r={3} fillOpacity={0.5} className="hero-pulse" style={{ animationDelay: `${i * 0.7}s` }} />
          </g>
        ))}
      </svg>
      <div className="absolute inset-x-0 bottom-0 h-24 bg-linear-to-t from-canvas to-transparent" />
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
            className="grid size-9 place-items-center rounded-full border-2 border-surface bg-accent-soft text-sm font-semibold text-accent-strong"
          >
            {user.name[0]}
          </li>
        ))}
      </ul>
      <p className="text-sm/5 text-muted">
        <span className="font-medium text-ink">{DEMO_USERS.length} demo users</span> across agencies, operations and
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
      <div className="overflow-hidden rounded-xl border border-line bg-surface shadow-overlay">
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
      <figcaption className="mt-3 text-xs text-muted sm:pl-[22rem]">{HERO_SHOT.caption}</figcaption>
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

const PORTAL_TONES: Tone[] = ['orange', 'blue', 'charcoal']

function Product() {
  return (
    <>
      <section
        aria-labelledby="product"
        className="relative isolate overflow-hidden bg-linear-to-b from-canvas via-accent-soft to-canvas py-20 sm:py-28"
      >
        <div aria-hidden className="absolute top-24 -left-40 -z-10 size-[28rem] rounded-full bg-brand-orange/10 blur-3xl" />
        <div aria-hidden className="absolute -right-32 bottom-0 -z-10 size-[30rem] rounded-full bg-brand-blue/15 blur-3xl" />
        <div className={WRAP}>
          <div data-reveal>
            <SectionHeading id="product" title="Three portals around one ticket">
              Each booking problem becomes one ticket. Agencies, TBO operations staff and hotels work on it from their
              own portal, and each sees only what is theirs.
            </SectionHeading>
          </div>
          <ul className="mt-12 grid gap-5 md:grid-cols-3">
            {PORTALS.map(({ icon: Icon, name, who, text }, index) => {
              const tone = TONES[PORTAL_TONES[index] ?? 'blue']
              return (
                <li key={name} data-reveal style={order(index)}>
                  <div className="relative h-full overflow-hidden rounded-2xl border border-line bg-surface p-6 shadow-raised transition-[translate,box-shadow] duration-300 hover:-translate-y-1 hover:shadow-overlay">
                    <Icon aria-hidden className="absolute -right-6 -bottom-6 size-32 text-ink opacity-[0.05]" />
                    <span className={cn('grid size-12 place-items-center rounded-xl text-white shadow-raised', tone)}>
                      <Icon aria-hidden className="size-6" />
                    </span>
                    <h3 className="mt-5 text-xl font-semibold tracking-tight">{name}</h3>
                    <p className="mt-1 text-sm text-muted">{who}</p>
                    <p className="relative mt-4 border-t border-line pt-4 text-sm/6 text-ink">{text}</p>
                  </div>
                </li>
              )
            })}
          </ul>
        </div>
      </section>

      {SHOWCASE.map((item, index) => {
        const extra = SHOWCASE_LIVE[item.title]
        return (
          <section
            key={item.title}
            aria-label={item.title}
            className={cn(
              'py-20 sm:py-24',
              index % 2 === 0 ? 'border-y border-line bg-surface' : 'bg-linear-to-b from-brand-orange-soft to-canvas',
            )}
          >
            <div className={WRAP}>
              {item.shot.width >= 1500 ? (
                <article>
                  <div data-reveal className="grid gap-3 lg:grid-cols-12 lg:gap-12">
                    <h3 className="text-2xl font-semibold tracking-tight lg:col-span-4">{item.title}</h3>
                    <p className="max-w-2xl text-base/7 text-muted lg:col-span-8">{item.text}</p>
                  </div>
                  <Screenshot shot={item.shot} path={extra?.path ?? ''} live={extra?.live} className="mt-10" />
                </article>
              ) : (
                <article className="grid items-center gap-10 lg:grid-cols-12 lg:gap-14">
                  <div data-reveal className={cn('lg:col-span-5', index % 4 === 3 && 'lg:order-last')}>
                    <h3 className="text-2xl font-semibold tracking-tight">{item.title}</h3>
                    <p className="mt-3 text-base/7 text-muted">{item.text}</p>
                  </div>
                  <Screenshot
                    shot={item.shot}
                    path={extra?.path ?? ''}
                    live={extra?.live}
                    className="mx-auto w-full max-w-2xl lg:col-span-7"
                  />
                </article>
              )}
            </div>
          </section>
        )
      })}
    </>
  )
}

/** The six capabilities that matter most to a judge or a new user; the rest are named in one line. */
const HEADLINE = ['Triage and queues', 'Due times', 'Assistant for agencies', 'Copilot for staff', 'Approvals', 'Insights']

const GROUP_TONES: Tone[] = ['blue', 'orange', 'charcoal']

function Capabilities() {
  const all = CAPABILITY_GROUPS.flatMap((group, groupIndex) =>
    group.items.map((item) => ({ ...item, tone: GROUP_TONES[groupIndex] ?? 'blue' })),
  )
  const shown = HEADLINE.map((title) => all.find((item) => item.title === title)).filter((item) => item !== undefined)
  const rest = all.filter((item) => !HEADLINE.includes(item.title))
  return (
    <section aria-labelledby="capabilities" className="relative isolate overflow-hidden border-y border-line bg-surface py-20 sm:py-28">
      <div aria-hidden className="absolute -top-32 right-[-8rem] -z-10 size-[26rem] rounded-full bg-brand-blue/10 blur-3xl" />
      <div aria-hidden className="absolute -bottom-40 left-1/3 -z-10 size-[24rem] rounded-full bg-brand-orange/10 blur-3xl" />
      <div className={WRAP}>
        <div data-reveal>
          <SectionHeading id="capabilities" title="What is in the demo today">
            Every item below is a working screen or service in this build. Bookings, payments and travel alerts come from
            a simulated provider.
          </SectionHeading>
        </div>
        <ul aria-label="Colour key" className="mt-6 flex flex-wrap gap-x-6 gap-y-2 text-sm text-muted">
          {CAPABILITY_GROUPS.map((group, groupIndex) => (
            <li key={group.title} className="inline-flex items-center gap-2">
              <span aria-hidden className={cn('size-2.5 rounded-full', TONES[GROUP_TONES[groupIndex] ?? 'blue'])} />
              {group.title}
            </li>
          ))}
        </ul>
        <ul className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {shown.map(({ icon: Icon, title, text, tone }, index) => (
            <li key={title} data-reveal style={order(index % 3)}>
              <div className="group h-full rounded-2xl border border-line bg-canvas p-6 transition-[translate,box-shadow,background-color] duration-300 hover:-translate-y-0.5 hover:bg-surface hover:shadow-overlay">
                <span
                  className={cn(
                    'grid size-11 place-items-center rounded-xl text-white shadow-raised transition-transform duration-300 group-hover:scale-105',
                    TONES[tone],
                  )}
                >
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

/** The step where the agency, and above a limit a manager, approves: the one place a person must act. */
const DECISION_STEP = 'Consent and approval'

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
          <span aria-hidden className="steps-progress absolute top-5 bottom-5 left-5 w-0.5 -translate-x-1/2 rounded-full bg-brand-orange" />
          {STEPS.map((step, index) => (
            <li key={step.title} data-reveal className="relative grid grid-cols-[2.5rem_1fr] gap-4 pb-9 last:pb-0">
              <span
                aria-hidden
                className={cn(
                  'relative grid size-10 place-items-center rounded-full text-sm font-semibold text-white shadow-raised ring-4 ring-canvas tabular-nums',
                  step.title === DECISION_STEP ? 'bg-brand-orange' : 'bg-accent',
                )}
              >
                {index + 1}
              </span>
              <div className="pt-2">
                <h3 className="font-semibold">
                  {step.title}
                  {step.title === DECISION_STEP && (
                    <span className="ml-2 inline-flex rounded-full border border-brand-orange-line bg-brand-orange-soft px-2 py-0.5 align-middle text-xs font-medium text-ink">
                      People decide here
                    </span>
                  )}
                </h3>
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
    <section aria-labelledby="security" className="bg-band py-20 text-on-band sm:py-28">
      <div className={WRAP}>
        <div className="max-w-2xl">
          <h2 id="security" className="scroll-mt-24 text-2xl font-semibold tracking-tight text-balance sm:text-3xl">
            Safeguards built into the workflow
          </h2>
          <p className="mt-3 text-base/7 text-on-band-muted">
            The assistant uses the same tools and checks as staff. It cannot move money or change a booking on its own.
          </p>
        </div>
        <dl className="mt-12 border-t border-band-line">
          {SAFEGUARDS.map((item) => (
            <div key={item.title} data-reveal className="grid gap-2 border-b border-band-line py-6 md:grid-cols-12 md:gap-12">
              <dt className="font-semibold md:col-span-4">{item.title}</dt>
              <dd className="text-sm/6 text-on-band-muted md:col-span-8 md:text-base/7">{item.text}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-8 max-w-3xl text-sm/6 text-on-band-muted">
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
          className="relative isolate overflow-hidden rounded-3xl border border-brand-orange-line bg-brand-orange-soft px-6 py-12 sm:px-12 sm:py-14"
        >
          <div aria-hidden className="absolute -top-24 -right-24 -z-10 size-80 rounded-full bg-brand-orange/30 blur-3xl" />
          <div className="flex flex-col gap-8 md:flex-row md:items-end md:justify-between">
            <div className="max-w-xl">
              <h2 id="try-it" className="text-3xl font-semibold tracking-tight text-balance">
                Try it as an agency, an operations lead or a hotel
              </h2>
              <p className="mt-3 text-base/7 text-muted">
                Pick a demo user on the sign-in page. Each role opens its own portal with synthetic bookings and tickets.
              </p>
            </div>
            <div className="flex flex-wrap gap-3">
              <Link
                to="/login"
                className={cn(primaryCta, 'h-12 px-6 text-base')}
              >
                Explore the demo
                <ArrowRight aria-hidden className="ml-2 size-4" />
              </Link>
              <Link
                to="/login?mode=account"
                className={cn(secondaryCta, 'h-12 px-6 text-base')}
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
    <footer className="bg-band text-on-band">
      <div className={cn(WRAP, 'grid gap-10 py-12 md:grid-cols-[1fr_auto]')}>
        <div className="max-w-md">
          <Wordmark tone="band" />
          <p className="mt-3 text-sm/6 text-on-band-muted">
            A booking-centred operations desk for travel agencies, TBO operations teams and hotels.
          </p>
        </div>
        <nav aria-label="Footer">
          <ul className="grid grid-cols-2 gap-x-10 gap-y-2 text-sm">
            {SECTIONS.map((section) => (
              <li key={section.id}>
                <a href={`#${section.id}`} className={cn('rounded text-on-band-muted hover:text-on-band', ON_BAND_FOCUS)}>
                  {section.label}
                </a>
              </li>
            ))}
            <li>
              <Link to="/login?mode=account" className={cn('rounded text-on-band-muted hover:text-on-band', ON_BAND_FOCUS)}>
                Sign in
              </Link>
            </li>
          </ul>
        </nav>
      </div>
      <div className="border-t border-band-line">
        <div className={cn(WRAP, 'flex flex-col gap-1 py-6 text-xs text-on-band-muted sm:flex-row sm:flex-wrap sm:gap-x-6')}>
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
