import { expect, test } from '@playwright/test'
import { API_URL } from '../ports'
import { enterDemoAs } from '../support'

test('the API is healthy, Sign in opens the account form, and every demo user is a click away', async ({ page, request }) => {
  const health = await request.get(`${API_URL}/api/v1/health`)
  expect(await health.json()).toMatchObject({ status: 'ok', db: 'ok' })

  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Travel operations, resolved')
  await page.getByRole('banner').getByRole('link', { name: 'Sign in' }).click()
  // Sign in opens on the account form, ready to type; the demo picker is still on the same page.
  await expect(page).toHaveURL(/\/login\?mode=account$/)
  await expect(page.getByLabel('Email')).toBeFocused()
  const demo = page.getByRole('region', { name: 'Try the demo' })
  let people = 0
  for (const role of ['Travel agency', 'TBO operations', 'Supplier']) {
    await demo.locator('label').filter({ hasText: new RegExp(`^${role}`) }).click()
    people += await demo.getByRole('group', { name: 'Sign in as' }).getByRole('radio').count()
  }
  expect(people).toBe(14)
})

for (const [user, area] of [
  ['Priya', 'Agency portal'],
  ['Anita', 'Operations'],
  ['Azure Creek', 'Supplier portal'],
]) {
  test(`${user} signs in through the API and lands in: ${area}`, async ({ page }) => {
    await page.goto('/login')
    await enterDemoAs(page, user)
    await expect(page.getByRole('banner')).toContainText(area)
    await page.reload()
    await expect(page.getByRole('banner')).toContainText(area)
    await page.getByRole('button', { name: 'Sign out' }).click()
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  })
}

test('a wrong password is refused', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('Email').fill('priya@monsoontrails.example')
  await page.getByLabel('Password').fill('not-the-password')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toContainText('not correct')
})
