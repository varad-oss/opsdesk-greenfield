import { Menu, X } from 'lucide-react'
import { type ReactNode, useEffect, useId, useRef, useState } from 'react'
import { Link } from 'react-router'
import { DEMO_USERS } from '@/api/fixtures/iam/demo-users'
import { cn } from '@/design'
import { CAPABILITY_GROUPS, HERO_SHOT, PORTALS, SAFEGUARDS, SECTIONS, type Shot, SHOWCASE, STEPS } from './content'

const WRAP = 'mx-auto w-full max-w-6xl px-5 sm:px-8'
const ON_NAVY_FOCUS = 'focus-visible:outline-accent-on-navy'

const primaryCta =
  'inline-flex h-10 items-center justify-center rounded-md bg-accent px-4 text-sm font-medium whitespace-nowrap text-white transition-colors hover:bg-accent-strong'
const secondaryOnNavy =
  'inline-flex h-10 items-center justify-center rounded-md border border-navy-line px-4 text-sm font-medium whitespace-nowrap text-on-navy transition-colors hover:bg-navy-raised'

function Wordmark({ className }: { className?: string }) {
  return (
    <span className={cn('inline-flex items-center gap-2 text-[1.05rem] font-semibold tracking-tight', className)}>
      <span aria-hidden className="grid size-6 place-items-center rounded bg-accent text-xs font-bold text-white">
        O
      </span>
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

function Screenshot({ shot, eager, className }: { shot: Shot; eager?: boolean; className?: string }) {
  return (
    <figure className={className}>
      <div className="overflow-hidden rounded-lg border border-line bg-surface shadow-[0_1px_2px_rgb(0_0_0/0.06),0_12px_32px_-12px_rgb(0_0_0/0.25)]">
        <img
          src={shot.src}
          width={shot.width}
          height={shot.height}
          alt={shot.alt}
          loading={eager ? 'eager' : 'lazy'}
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
    <section aria-labelledby="hero-title" className="bg-navy text-on-navy">
      <div className={cn(WRAP, 'flow-root pt-14 sm:pt-20')}>
        <div className="max-w-3xl">
          <h1 id="hero-title" className="text-4xl/[1.1] font-semibold tracking-tight text-balance sm:text-5xl/[1.08]">
            Travel operations, resolved&nbsp;— not just ticketed.
          </h1>
          <p className="mt-5 max-w-2xl text-lg/8 text-on-navy-muted">
            OpsDesk is a booking-centred operations desk for TBO. Agencies raise booking problems, operations teams triage
            them against deadlines, hotels reply in their own portal, and an AI assistant investigates and proposes fixes
            that only go ahead once people consent and approve.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to="/login" className={cn(primaryCta, ON_NAVY_FOCUS)}>
              Explore the demo
            </Link>
            <a href="#how-it-works" className={cn(secondaryOnNavy, ON_NAVY_FOCUS)}>
              See how it works
            </a>
          </div>
          <p className="mt-5 text-sm text-on-navy-muted">
            {DEMO_USERS.length} demo users across agencies, operations and hotels. No account needed.
          </p>
        </div>
        <Screenshot shot={HERO_SHOT} eager className="relative z-10 -mb-28 pt-12 sm:-mb-48 sm:pt-16" />
      </div>
    </section>
  )
}

function Product() {
  return (
    <section aria-labelledby="product" className="pt-40 sm:pt-64">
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

function Capabilities() {
  return (
    <section aria-labelledby="capabilities" className="mt-28 border-y border-line bg-surface py-20 sm:mt-36 sm:py-24">
      <div className={WRAP}>
        <SectionHeading id="capabilities" title="What is in the demo today">
          Every item below is a working screen or service in this build. Bookings, payments and travel alerts come from a
          simulated provider.
        </SectionHeading>
        <div className="mt-12 grid gap-12 lg:grid-cols-3 lg:gap-10">
          {CAPABILITY_GROUPS.map((group) => (
            <div key={group.title}>
              <h3 className="border-b border-line pb-3 text-sm font-semibold text-accent">{group.title}</h3>
              <ul className="mt-2 divide-y divide-line">
                {group.items.map(({ icon: Icon, title, text }) => (
                  <li key={title} className="flex gap-3 py-4">
                    <Icon aria-hidden className="mt-0.5 size-4 shrink-0 text-accent" />
                    <div>
                      <p className="text-sm font-medium">{title}</p>
                      <p className="mt-1 text-sm/6 text-muted">{text}</p>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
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
          <Wordmark className="text-ink" />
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
