import { expect, test } from '@playwright/test'

test('Priya cancels TBOH-418230 end to end and sees cancelled only after verification', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('Email').fill('priya@monsoontrails.example')
  await page.getByLabel('Password').fill('opsdesk-demo')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('banner')).toContainText('Agency portal')

  await page.goto('/agency/assist')
  const composer = page.getByRole('textbox')
  await composer.fill('Please cancel TBOH-418230 for the Raos, flight cancelled')
  await page.getByRole('button', { name: /send/i }).click()

  // Option 1 (requested cancellation with ₹18,400 charge) and pending consent card appear.
  await expect(page.getByText(/TBOH-418230/)).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText(/18,400/)).toBeVisible({ timeout: 15_000 })

  const approveButton = page.getByRole('button', { name: /approve/i })
  await expect(approveButton).toBeVisible({ timeout: 15_000 })
  await approveButton.click()

  // Only after verification does the reply state the booking is cancelled and verified.
  await expect(page.getByText(/cancelled and verified/i)).toBeVisible({ timeout: 15_000 })
})
