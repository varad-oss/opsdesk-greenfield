import { type Browser, expect, type Page } from '@playwright/test'
import { WEB_URL } from './ports'

/** A signed-in page in a browser session of its own, so that one test can act as several people. */
export async function signIn(browser: Browser, name: string) {
  const page = await (await browser.newContext({ baseURL: WEB_URL })).newPage()
  await page.goto('/login')
  await enterDemoAs(page, name)
  await expect(page.getByRole('banner')).toContainText(name)
  return page
}

/** On the sign-in page: picks the person's role, then the person, then enters the demo. */
export async function enterDemoAs(page: Page, name: string) {
  const demo = page.getByRole('region', { name: 'Try the demo' })
  // The radios are visually hidden inside their cards, so a person clicks the card: the test does too.
  const card = (label: RegExp) => demo.locator('label').filter({ has: page.getByRole('radio', { name: label }) })
  for (const role of ['Travel agency', 'TBO operations', 'Supplier']) {
    await card(new RegExp(`^${role}`)).click()
    const person = new RegExp(`^${name}\\b`)
    if (await card(person).count()) {
      await card(person).click()
      await demo.getByRole('button', { name: `Enter demo as ${name}` }).click()
      return
    }
  }
  throw new Error(`No demo user is called ${name}`)
}

/**
 * A short label that keeps one run's records apart, e.g. "run m5x0k2qa". Not a raw 13-digit
 * timestamp, which reads as junk wherever the record shows up later.
 */
export const runLabel = () => `run ${Date.now().toString(36)}`
