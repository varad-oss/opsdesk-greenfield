import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, test } from '@playwright/test'
import { enterDemoAs } from '../support'

/**
 * Every screen, as each kind of user sees it, checked for what a person should never have to read:
 * internal IDs, enum codes, raw timestamps; type off the scale; sideways scrolling at any width; and
 * accessibility violations that axe rates serious or critical.
 */

/** `open`: follow the first link on `path` that starts with it. `optional`: skip if there is none (fresh seed). */
type Screen = { path: string; open?: string; optional?: boolean }

const SCREENS: Record<string, { who: string; screens: Screen[] }> = {
  public: { who: '', screens: [{ path: '/' }, { path: '/login' }] },
  operations: {
    who: 'Vikram',
    screens: [
      { path: '/ops/overview' },
      { path: '/ops/triage' },
      { path: '/ops/mine' },
      { path: '/ops/at-risk' },
      { path: '/ops/at-risk', open: '/ops/tickets/' },
      { path: '/ops/escalations' },
      { path: '/ops/browse' },
      { path: '/ops/approvals' },
      { path: '/ops/disruptions' },
      { path: '/ops/insights' },
      { path: '/ops/exports' },
      { path: '/ops/evals' },
    ],
  },
  agency: {
    who: 'Priya',
    screens: [
      { path: '/agency/home' },
      { path: '/agency/tickets' },
      { path: '/agency/tickets', open: '/agency/tickets/' },
      { path: '/agency/assist' },
      { path: '/agency/assist', open: '/agency/assist/', optional: true },
      { path: '/agency/bookings' },
      { path: '/agency/bookings', open: '/agency/bookings/' },
      { path: '/agency/refunds' },
      { path: '/agency/alerts' },
    ],
  },
  supplier: {
    who: 'Azure Creek',
    screens: [
      { path: '/supplier/overview' },
      { path: '/supplier/inbox' },
      { path: '/supplier/inbox', open: '/supplier/' },
      { path: '/supplier/stays' },
      { path: '/supplier/answered' },
    ],
  },
}

/** The type scale in px (design system, section 2). Anything else is a one-off size. */
const SCALE = new Set([12, 13, 14, 16, 20, 24, 32, 40, 56, 72])

const LEAKS: [string, RegExp][] = [
  ['an internal ID', /\b(?:tkt|ses|run|opn|cns|apr|agy|usr|sup|bki|quo|thr|doc|evt|esc)_[a-z0-9_]{3,}\b/i],
  // A bare ULID. The simulated supplier builds its own references from one (CNX-01…); those are the
  // supplier's reference, which a person may need to quote, so they are allowed here.
  ['a ULID', /(?<![A-Z]{2,4}-)\b[0-9A-HJKMNP-TV-Z]{26}\b/],
  ['a raw timestamp', /\b1\d{12}\b/],
  ['an ISO timestamp', /\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/],
  ['an enum code', /\b[a-z]+(?:_[a-z]+)+\b/],
]

async function settle(page: Page) {
  await page.waitForLoadState('load')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible({ timeout: 15_000 })
  await expect(page.locator('[aria-busy="true"], .animate-pulse')).toHaveCount(0, { timeout: 15_000 })
  await page.waitForTimeout(500)
}

async function check(page: Page, label: string) {
  await settle(page)
  const text = await page.locator('body').innerText()
  if (process.env.CRAWL_DEBUG) console.log(label, text.length, JSON.stringify(text.slice(0, 160)))
  for (const [what, pattern] of LEAKS) {
    const found = text.match(pattern)
    expect.soft(found?.[0], `${label} shows ${what}`).toBeUndefined()
  }

  const sizes = await page.evaluate(() => {
    const seen = new Map<number, string>()
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const element = node.parentElement
      if (!element || !node.textContent?.trim() || element.closest('svg, [aria-hidden="true"], .sr-only')) continue
      const box = element.getBoundingClientRect()
      if (!box.width || !box.height) continue
      const size = Math.round(parseFloat(getComputedStyle(element).fontSize) * 100) / 100
      if (!seen.has(size)) seen.set(size, node.textContent.trim().slice(0, 40))
    }
    return [...seen]
  })
  for (const [size, sample] of sizes) {
    expect.soft(SCALE.has(size), `${label}: ${size}px is off the type scale ("${sample}")`).toBe(true)
  }

  const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze()
  const serious = axe.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')
  expect
    .soft(
      serious.map((v) => `${v.id}: ${v.nodes.length}× ${v.nodes[0]?.target.join(' ')}`),
      `${label} has accessibility violations`,
    )
    .toEqual([])
}

async function open(page: Page, screen: Screen) {
  await page.goto(screen.path)
  if (!screen.open) return `${screen.path}`
  await settle(page)
  const link = page.locator(`main a[href^="${screen.open}"]`).first()
  if (screen.optional && !(await link.count())) return null
  await link.waitFor({ timeout: 15_000 })
  await page.goto((await link.getAttribute('href'))!)
  return `${screen.open}…`
}

/** Phone, large phone, tablet, small laptop, laptop, desktop, wide desktop. */
const WIDTHS = [360, 390, 768, 1024, 1280, 1440, 1920]

for (const [area, { who, screens }] of Object.entries(SCREENS)) {
  for (const width of WIDTHS) {
    test(`${area} screens read as words, stay on the type scale and pass axe at ${width}px`, async ({ page }) => {
      test.setTimeout(180_000)
      await page.setViewportSize({ width, height: width < 768 ? 800 : width < 1280 ? 1000 : 900 })
      if (who) {
        await page.goto('/login')
        await enterDemoAs(page, who)
        await page.waitForURL(/\/(ops|agency|supplier)\//)
      }
      for (const screen of screens) {
        const opened = await open(page, screen)
        if (opened === null) continue
        const label = `${opened} at ${width}px`
        await check(page, label)
        const wide = await page.evaluate(() => document.documentElement.scrollWidth)
        expect.soft(wide, `${label} scrolls sideways`).toBeLessThanOrEqual(width)
      }
    })
  }
}
