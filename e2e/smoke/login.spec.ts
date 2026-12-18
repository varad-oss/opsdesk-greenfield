import { expect, test } from '@playwright/test'

test('the API is healthy and the login page lists every demo user', async ({ page, request }) => {
  const health = await request.get('http://localhost:8000/api/v1/health')
  expect(await health.json()).toMatchObject({ status: 'ok', db: 'ok' })

  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole('region', { name: 'Demo users' }).getByRole('button')).toHaveCount(14)
})
