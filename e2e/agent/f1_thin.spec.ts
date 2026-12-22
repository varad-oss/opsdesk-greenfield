import { expect, test } from '@playwright/test'
import { enterDemoAs } from '../support'

test('Priya runs the flagship multi-issue flow: cancel TBOH-418230, refund TBOH-415907, reconfirm TBOH-421664', async ({
  page,
}) => {
  // The first agent turn on a fresh server loads the embedding model (a download in CI).
  test.setTimeout(150_000)
  await page.goto('/login')
  await enterDemoAs(page, 'Priya')
  await expect(page.getByRole('banner')).toContainText('Agency portal')

  await page.goto('/agency/assist')
  await page.getByRole('button', { name: 'New conversation' }).click()
  await expect(page).toHaveURL(/\/agency\/assist\/[^/]+$/)

  await page
    .getByLabel('Message')
    .fill(
      "Hi, Mr & Mrs Rao were flying BOM-DXB on SkyIndus SI 421 but the airline cancelled it because of the airspace closure, notice attached. Please cancel their Dubai hotel without charges. Also the Kapoor refund for Phuket still hasn't come, it's been 9 days. And can you check the Singapore booking for Ms Iyer next month is reconfirmed?",
    )
  await page.getByRole('button', { name: 'Send' }).click()

  // Option 1 is the requested cancellation at its exact charge, behind a consent card;
  // refund RF-77120 (TBOH-415907) and reconfirmation HL-55102 (TBOH-421664) are answered in the same run.
  const approve = page.getByRole('button', { name: 'Approve' })
  await expect(approve).toBeVisible({ timeout: 120_000 })
  await expect(page.getByText(/18,400/).first()).toBeVisible()
  await expect(page.getByText(/RF-77120/).first()).toBeVisible()
  await expect(page.getByText(/HL-55102/).first()).toBeVisible()
  await expect(page.getByText(/cancelled and verified/i)).toHaveCount(0)
  await approve.click()

  // Only after verification does the reply say the booking is cancelled.
  await expect(page.getByText(/cancelled and verified/i).first()).toBeVisible({ timeout: 15_000 })
})
