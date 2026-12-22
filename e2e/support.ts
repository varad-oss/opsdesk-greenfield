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
  for (const role of ['Travel agency', 'TBO operations', 'Supplier']) {
    await demo.getByRole('radio', { name: new RegExp(`^${role}`) }).check()
    const person = demo.getByRole('radio', { name: new RegExp(`^${name}\\b`) })
    if (await person.count()) {
      await person.check()
      await demo.getByRole('button', { name: `Enter demo as ${name}` }).click()
      return
    }
  }
  throw new Error(`No demo user is called ${name}`)
}
