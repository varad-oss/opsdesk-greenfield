import { expect, test } from '@playwright/test'
import { API_URL } from '../ports'

test('the API is healthy, and Sign in on the homepage leads to every demo user', async ({ page, request }) => {
  const health = await request.get(`${API_URL}/api/v1/health`)
  expect(await health.json()).toMatchObject({ status: 'ok', db: 'ok' })

  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Travel operations, resolved')
  await page.getByRole('banner').getByRole('link', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole('region', { name: 'Demo users' }).getByRole('button')).toHaveCount(14)
})

for (const [user, area] of [
  ['Priya', 'Agency portal'],
  ['Anita', 'Operations'],
  ['Azure Creek', 'Supplier portal'],
]) {
  test(`${user} signs in through the API and lands in: ${area}`, async ({ page }) => {
    await page.goto('/login')
    await page.getByRole('button', { name: user }).click()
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
