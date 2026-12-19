import { expect, test } from '@playwright/test'
import { signIn } from '../support'

// Journey E, part 1 (02_PS_TRACEABILITY_MATRIX.md): a lead sees a top theme, opens its tickets, and links it to
// product work.
test('a lead finds a theme, opens its tickets and links it to product work', async ({ browser }) => {
  const subject = `Need a GST invoice, ${Date.now()}`
  const wei = await signIn(browser, 'Wei')
  await wei.getByRole('navigation').getByRole('link', { name: 'Tickets', exact: true }).click()
  await wei.getByRole('button', { name: 'New ticket' }).click()
  await wei.getByLabel('Subject').fill(subject)
  await wei.getByLabel('Details').fill('Please send the tax invoice for our last booking.')
  await wei.getByRole('button', { name: 'Raise ticket' }).click()
  await expect(wei.getByRole('heading', { level: 1, name: subject })).toBeVisible()

  const vikram = await signIn(browser, 'Vikram')
  await vikram.getByRole('link', { name: 'Insights' }).click()
  const themes = vikram.getByRole('list', { name: 'Themes this week' })
  await expect(themes.getByRole('button', { name: /refund delay/i })).toBeVisible()

  // The list changes by itself when the job has sorted the new ticket.
  await vikram.getByRole('button', { name: 'Update themes' }).click()
  await themes.getByRole('button', { name: /Invoice request/ }).click()
  await expect(vikram.getByRole('link', { name: subject })).toBeVisible()

  const key = `PAY-${Date.now()}`
  await vikram.getByRole('button', { name: /Link product work|Change link/ }).click()
  await vikram.getByLabel('Issue key or web address').fill(key)
  await vikram.getByRole('button', { name: 'Save link' }).click()
  await expect(vikram.getByText(`Jira: ${key}`)).toBeVisible()
  await vikram.reload()
  await expect(vikram.getByText(`Jira: ${key}`)).toBeVisible()

  await vikram.getByRole('link', { name: subject }).click()
  await expect(vikram.getByRole('heading', { level: 1, name: subject })).toBeVisible()
})
