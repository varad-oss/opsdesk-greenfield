import { Menu, X } from 'lucide-react'
import { type ReactNode, useEffect, useId, useRef, useState } from 'react'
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
            to="/login"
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
            <Link to="/login" className={cn('block rounded-md px-3 py-2.5 text-on-navy hover:bg-navy-raised', ON_NAVY_FOCUS)}>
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
    <figure className={className}>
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
    <section aria-labelledby="hero-title" className="overflow-hidden bg-navy text-on-navy">
      <div className={cn(WRAP, 'grid items-center gap-12 py-14 sm:py-20 lg:grid-cols-12 lg:gap-10 lg:py-24')}>
        <div className="lg:col-span-6 xl:col-span-5">
          <h1 id="hero-title" className="text-4xl/[1.08] font-[650] tracking-tight text-balance sm:text-5xl/[1.05] lg:text-4xl/[1.08] xl:text-5xl/[1.05]">
            Travel operations, resolved&nbsp;— not just ticketed.
          </h1>
          <p className="mt-5 max-w-xl text-xl/8 text-on-navy-muted">
            One desk where agencies raise booking problems, TBO operations works them by deadline, hotels reply, and an
            assistant proposes fixes that people approve.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to="/login" className={cn(primaryCta, 'h-11 px-5 text-base', ON_NAVY_FOCUS)}>
              Explore the demo
            </Link>
            <a href="#how-it-works" className={cn(secondaryOnNavy, 'h-11 px-5 text-base', ON_NAVY_FOCUS)}>
              See how it works
            </a>
          </div>
          <p className="mt-5 text-sm text-on-navy-muted">
            {DEMO_USERS.length} demo users across agencies, operations and hotels. No account needed.
          </p>
        </div>
        <HeroShot />
      </div>
    </section>
  )
}

/**
 * The product at a size you can read: the top-left of the ticket workspace, cropped instead of
 * shrunk, in a frame that bleeds off the right edge on wide screens.
 */
function HeroShot() {
  return (
    <figure className="lg:col-span-6 lg:-mr-24 xl:col-span-7 xl:-mr-40">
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
      <figcaption className="mt-3 text-xs text-on-navy-muted">{HERO_SHOT.caption}</figcaption>
    </figure>
  )
}

function Product() {
  return (
    <section aria-labelledby="product" className="pt-20 sm:pt-28">
      <div className={WRAP}>
        <SectionHeading id="product" title="Three portals around one ticket">
          Each booking problem becomes one ticket. Agencies, TBO operations staff and hotels work on it from their own
          portal, and each sees only what is theirs.
        </SectionHeading>
        <dl className="mt-10 grid gap-8 border-t border-line pt-8 md:grid-cols-3 md:gap-10">
          {PORTALS.map((portal) => (
            <div key={portal.name}>
              <dt>
                <span className="block text-base font-semibold">{portal.name}</span>
                <span className="block text-sm text-muted">{portal.who}</span>
              </dt>
              <dd className="mt-3 text-sm/6 text-ink">{portal.text}</dd>
            </div>
          ))}
        </dl>

        <div className="mt-20 grid gap-20 sm:mt-28 sm:gap-28">
          {SHOWCASE.map((item, index) =>
            item.shot.width >= 1500 ? (
              <article key={item.title}>
                <div className="grid gap-3 lg:grid-cols-12 lg:gap-12">
                  <h3 className="text-xl font-semibold tracking-tight lg:col-span-4">{item.title}</h3>
                  <p className="max-w-2xl text-base/7 text-muted lg:col-span-8">{item.text}</p>
                </div>
                <Screenshot shot={item.shot} className="mt-8" />
              </article>
            ) : (
              <article key={item.title} className="grid items-center gap-8 lg:grid-cols-12 lg:gap-12">
                <div className={cn('lg:col-span-5', index % 4 === 3 && 'lg:order-last')}>
                  <h3 className="text-xl font-semibold tracking-tight">{item.title}</h3>
                  <p className="mt-3 text-base/7 text-muted">{item.text}</p>
                </div>
                <Screenshot shot={item.shot} className="mx-auto w-full max-w-2xl lg:col-span-7" />
              </article>
            ),
          )}
        </div>
      </div>
    </section>
  )
}

/** The six capabilities that matter most to a judge or a new user; the rest are named in one line. */
const HEADLINE = ['Triage and queues', 'Due times', 'Assistant for agencies', 'Copilot for staff', 'Approvals', 'Insights']

function Capabilities() {
  const all = CAPABILITY_GROUPS.flatMap((group) => group.items)
  const shown = HEADLINE.map((title) => all.find((item) => item.title === title)).filter((item) => item !== undefined)
  const rest = all.filter((item) => !HEADLINE.includes(item.title))
  return (
    <section aria-labelledby="capabilities" className="mt-28 border-y border-line bg-surface py-20 sm:mt-36 sm:py-24">
      <div className={WRAP}>
        <SectionHeading id="capabilities" title="What is in the demo today">
          Every item below is a working screen or service in this build. Bookings, payments and travel alerts come from a
          simulated provider.
        </SectionHeading>
        <ul className="mt-12 grid gap-x-10 gap-y-10 sm:grid-cols-2 lg:grid-cols-3">
          {shown.map(({ icon: Icon, title, text }) => (
            <li key={title}>
              <span className="grid size-10 place-items-center rounded-lg bg-accent-soft text-accent-strong">
                <Icon aria-hidden className="size-5" />
              </span>
              <h3 className="mt-4 font-semibold">{title}</h3>
              <p className="mt-1.5 text-sm/6 text-muted">{text}</p>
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
          <div className="lg:sticky lg:top-28">
            <SectionHeading id="how-it-works" title="From a booking problem to a verified fix">
              The same seven steps run whether a person or the assistant does the work. People decide at the points where
              money or a booking changes.
            </SectionHeading>
          </div>
        </div>
        <ol className="lg:col-span-8">
          {STEPS.map((step, index) => (
            <li key={step.title} className="relative grid grid-cols-[2.5rem_1fr] gap-4 pb-9 last:pb-0">
              {index < STEPS.length - 1 && (
                <span aria-hidden className="absolute top-10 bottom-1 left-[1.25rem] w-px -translate-x-1/2 bg-line" />
              )}
              <span
                aria-hidden
                className="grid size-10 place-items-center rounded-full border border-line bg-surface text-sm font-semibold text-accent tabular-nums"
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
            <div key={item.title} className="grid gap-2 border-b border-navy-line py-6 md:grid-cols-12 md:gap-12">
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
      <div className={cn(WRAP, 'flex flex-col gap-6 md:flex-row md:items-end md:justify-between')}>
        <div className="max-w-xl">
          <h2 id="try-it" className="text-2xl font-semibold tracking-tight sm:text-3xl">
            Try it as an agency, an operations lead or a hotel
          </h2>
          <p className="mt-3 text-base/7 text-muted">
            Pick a demo user on the sign-in page. Each role opens its own portal with synthetic bookings and tickets.
          </p>
        </div>
        <div className="flex flex-wrap gap-3">
          <Link to="/login" className={primaryCta}>
            Explore the demo
          </Link>
          <Link
            to="/login"
            className="inline-flex h-10 items-center justify-center rounded-md border border-line bg-surface px-4 text-sm font-medium hover:bg-sunken"
          >
            Sign in
          </Link>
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
              <Link to="/login" className="text-muted hover:text-ink">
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

/** The public page at `/` for signed-out visitors. Signed-in users are sent to their own section instead. */
export function HomePage() {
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
      <main id="main" tabIndex={-1} className="outline-none">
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
