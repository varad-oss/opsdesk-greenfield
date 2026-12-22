import { expect, test } from '@playwright/test'
import { enterDemoAs } from '../support'

test('signed-out visitors get the homepage, and Explore the demo leads to sign-in', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toContainText('Travel operations, resolved')
  for (const image of await page.locator('main img').all()) {
    await image.scrollIntoViewIfNeeded()
    await expect.poll(() => image.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0)).toBe(true)
  }
  await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'How it works' }).click()
  await expect(page).toHaveURL(/#how-it-works$/)
  await expect(page.getByRole('heading', { level: 2, name: /verified fix/ })).toBeInViewport()

  await page.getByRole('banner').getByRole('link', { name: 'Explore the demo' }).click()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await enterDemoAs(page, 'Vikram')
  await expect(page.getByRole('banner')).toContainText('Operations')

  // Signed in, the root address goes straight to the user's own section.
  await page.goto('/')
  await expect(page).toHaveURL(/\/ops\//)
  await expect(page.getByRole('banner')).toContainText('Operations')
})

test('on a phone the menu opens, closes and nothing scrolls sideways', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 760 })
  await page.goto('/')
  const menu = page.getByRole('button', { name: 'Menu' })
  await expect(menu).toHaveAttribute('aria-expanded', 'false')
  await menu.click()
  await expect(menu).toHaveAttribute('aria-expanded', 'true')
  await page.getByRole('navigation', { name: 'Site' }).getByRole('link', { name: 'Security' }).click()
  await expect(menu).toHaveAttribute('aria-expanded', 'false')
  await expect(page.getByRole('heading', { level: 2, name: /Safeguards/ })).toBeInViewport()
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBe(0)
})
