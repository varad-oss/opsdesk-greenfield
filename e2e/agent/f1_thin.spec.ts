import { expect, test } from '@playwright/test'

test('Priya cancels TBOH-418230 end to end and sees cancelled only after verification', async ({ page }) => {
  // The first agent turn on a fresh server loads the embedding model (a download in CI).
  test.setTimeout(150_000)
  await page.goto('/login')
  await page.getByRole('button', { name: 'Priya' }).click()
  await expect(page.getByRole('banner')).toContainText('Agency portal')

  await page.goto('/agency/assist')
  await page.getByRole('button', { name: 'New conversation' }).click()
  await expect(page).toHaveURL(/\/agency\/assist\/[^/]+$/)

  await page.getByLabel('Message').fill('Please cancel TBOH-418230 for the Raos, flight cancelled')
  await page.getByRole('button', { name: 'Send' }).click()

  // Option 1 is the requested cancellation at its exact charge, behind a consent card.
  const approve = page.getByRole('button', { name: 'Approve' })
  await expect(approve).toBeVisible({ timeout: 120_000 })
  await expect(page.getByText(/18,400/).first()).toBeVisible()
  await expect(page.getByText(/cancelled and verified/i)).toHaveCount(0)
  await approve.click()

  // Only after verification does the reply say the booking is cancelled.
  await expect(page.getByText(/cancelled and verified/i)).toBeVisible({ timeout: 15_000 })
})
