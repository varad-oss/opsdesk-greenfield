import { expect, test } from '@playwright/test'
import { runLabel, signIn } from '../support'

test('an agency raises a ticket and reads the answer, but never the internal note', async ({ browser }) => {
  const subject = `Invoice for TBOH-415907, ${runLabel()}`
  const priya = await signIn(browser, 'Priya')
  await priya.getByRole('navigation').getByRole('link', { name: 'Tickets', exact: true }).click()
  await priya.getByRole('button', { name: 'New ticket' }).click()
  await priya.getByLabel('Subject').fill(subject)
  await priya.getByLabel('Details').fill('Please send the GST invoice.')
  await priya.getByLabel('Booking reference (optional)').fill('TBOH-415907')
  await priya.getByRole('button', { name: 'Use “Invoice request”' }).click()
  await priya.getByRole('button', { name: 'Raise ticket' }).click()
  await expect(priya.getByRole('heading', { level: 1, name: subject })).toBeVisible()
  const path = new URL(priya.url()).pathname

  const mei = await signIn(browser, 'Mei')
  await mei.goto('/ops/mine')
  await mei.getByRole('link', { name: subject }).click()
  await mei.getByRole('tab', { name: 'Internal note' }).click()
  await mei.getByRole('textbox', { name: 'Internal note' }).fill('Finance is slow this week.')
  await mei.getByRole('button', { name: 'Add note' }).click()
  await expect(mei.getByText('Finance is slow this week.')).toBeVisible()
  await mei.getByRole('tab', { name: 'Reply' }).click()
  await mei.getByLabel('Reply to the agency').fill('The invoice is on its way.')
  await mei.getByRole('button', { name: 'Send reply' }).click()

  // Priya does not reload.
  await expect(priya.getByText('The invoice is on its way.')).toBeVisible()
  await expect(priya.getByText('Finance is slow this week.')).toHaveCount(0)

  const layla = await signIn(browser, 'Layla')
  await layla.goto('/agency/tickets')
  await expect(layla.getByRole('link', { name: /Airspace closure/ })).toBeVisible()
  await expect(layla.getByRole('link', { name: subject })).toHaveCount(0)
  await layla.goto(path)
  await expect(layla.getByText('Ticket not found')).toBeVisible()
})
