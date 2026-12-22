import { expect, test } from '@playwright/test'
import { runLabel, signIn } from '../support'

test('a saved reply is sent, and the agency rates the resolved ticket', async ({ browser }) => {
  const subject = `Invoice copy please, ${runLabel()}`
  const layla = await signIn(browser, 'Layla')
  await layla.getByRole('navigation').getByRole('link', { name: 'Tickets', exact: true }).click()
  await layla.getByRole('button', { name: 'New ticket' }).click()
  await layla.getByLabel('Subject').fill(subject)
  await layla.getByLabel('Details').fill('Please send it.')
  await layla.getByLabel('Booking reference (optional)').fill('TBOH-430115')
  await layla.getByRole('button', { name: 'Raise ticket' }).click()
  await expect(layla.getByRole('heading', { level: 1, name: subject })).toBeVisible()

  const anita = await signIn(browser, 'Anita')
  await anita.goto(layla.url().replace('/agency/', '/ops/'))
  await anita.getByLabel('Insert a saved reply').selectOption('Is this solved?')
  await anita.getByRole('button', { name: 'Send reply' }).click()
  await expect(layla.getByText('We believe booking TBOH-430115 is taken care of.')).toBeVisible()
  await anita.getByRole('button', { name: 'Resolve' }).click()
  await anita.getByRole('dialog').getByRole('button', { name: 'Resolve' }).click()

  await layla.getByRole('radio', { name: '4' }).check()
  await layla.getByRole('button', { name: 'Send rating' }).click()
  await expect(layla.getByText('You rated this 4 out of 5')).toBeVisible()
  await anita.reload()
  await expect(anita.getByText('The agency rated this 4 out of 5')).toBeVisible()
})
