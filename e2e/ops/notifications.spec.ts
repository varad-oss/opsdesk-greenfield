import { expect, test } from '@playwright/test'
import { runLabel, signIn } from '../support'

test('people hear of new work and of replies without reloading', async ({ browser }) => {
  const subject = `Guest at the desk, no room, ${runLabel()}`
  const anita = await signIn(browser, 'Anita')
  await anita.goto('/ops/triage')
  await expect(anita.getByRole('heading', { level: 1 })).toBeVisible()
  const layla = await signIn(browser, 'Layla')
  await layla.getByRole('navigation').getByRole('link', { name: 'Tickets', exact: true }).click()
  await layla.getByRole('button', { name: 'New ticket' }).click()
  await layla.getByLabel('Subject').fill(subject)
  await layla.getByLabel('Details').fill('Please help.')
  await layla.getByLabel('Booking reference (optional)').fill('TBOH-430115')
  await layla.getByRole('button', { name: 'Raise ticket' }).click()
  await expect(layla.getByRole('heading', { level: 1, name: subject })).toBeVisible()

  await anita.getByRole('button', { name: /^Notifications/ }).click()
  await anita.getByRole('link', { name: subject }).filter({ hasText: 'is assigned to you' }).click()
  await expect(anita.getByRole('heading', { level: 1, name: subject })).toBeVisible()

  const answer = `A room is ready. ${runLabel()}`
  await anita.getByLabel('Reply to the agency').fill(answer)
  await anita.getByRole('button', { name: 'Send reply' }).click()
  await layla.getByRole('button', { name: /^Notifications/ }).click()
  const news = layla.getByRole('link', { name: subject }).filter({ hasText: 'has a new reply' })
  await news.click()
  await expect(layla.getByText(answer)).toBeVisible()

  // Rahul is looking at the triage queue when the ticket comes back to it.
  const rahul = await signIn(browser, 'Rahul')
  await rahul.goto('/ops/triage')
  await expect(rahul.getByRole('heading', { level: 1, name: 'Triage' })).toBeVisible()
  await expect(rahul.getByRole('link', { name: subject })).toHaveCount(0)
  await anita.getByRole('button', { name: 'Reassign' }).click()
  await anita.getByRole('button', { name: 'Put back in triage' }).click()
  await expect(rahul.getByRole('link', { name: subject })).toBeVisible()
})
