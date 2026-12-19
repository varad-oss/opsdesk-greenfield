import { type Browser, expect } from '@playwright/test'

/** A signed-in page in a browser session of its own, so that one test can act as several people. */
export async function signIn(browser: Browser, name: string) {
  const page = await (await browser.newContext({ baseURL: 'http://localhost:5173' })).newPage()
  await page.goto('/login')
  await page.getByRole('button', { name }).click()
  await expect(page.getByRole('banner')).toContainText(name)
  return page
}
