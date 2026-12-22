import { expect, test } from '@playwright/test'
import { runLabel, signIn } from '../support'

// Journey D (02_PS_TRACEABILITY_MATRIX.md): a case near its free cancellation deadline turns at risk, is escalated,
// and is worked from the escalation manager's queue.
test('a ticket close to its deadline is escalated, accepted and returned', async ({ browser }) => {
  const title = 'Cancel before the free deadline passes' // OD-11002: the seed puts its deadline three hours ahead
  const reason = `Supplier is silent, ${runLabel()}`
  const rahul = await signIn(browser, 'Rahul')
  await rahul.getByRole('link', { name: 'At risk' }).click()
  const atRisk = rahul.getByRole('row').filter({ hasText: title })
  await expect(atRisk).toContainText(/At risk|Past due/)
  await atRisk.getByRole('link').click()
  await expect(rahul.getByText('set by the free cancellation deadline')).toBeVisible()

  const esha = await signIn(browser, 'Esha')
  await esha.getByRole('navigation').getByRole('link', { name: 'Escalations' }).click()
  await expect(esha.getByRole('heading', { level: 1, name: 'Escalations' })).toBeVisible()

  await rahul.getByRole('button', { name: 'Escalate' }).click()
  await rahul.getByLabel('Reason').fill(reason)
  await rahul.getByLabel('Send to').selectOption({ label: 'Esha' })
  await rahul.getByRole('dialog').getByRole('button', { name: 'Escalate' }).click()
  await expect(rahul.getByRole('region', { name: 'Escalation' })).toContainText('Waiting for Esha')

  // Neither of them reloads.
  const row = esha.getByRole('row').filter({ hasText: reason })
  await expect(row).toContainText('From Rahul')
  await row.getByRole('button', { name: 'Accept' }).click()
  await expect(row).toContainText('Accepted by Esha')
  await expect(rahul.getByRole('region', { name: 'Escalation' })).toContainText('Accepted by Esha')

  // Returning it also leaves the ticket ready for the next run.
  await row.getByRole('link').click()
  await esha.getByRole('button', { name: 'Return to desk' }).click()
  await esha.getByLabel('Note (optional)').fill('Call the hotel directly.')
  await esha.getByRole('dialog').getByRole('button', { name: 'Return to desk' }).click()
  await expect(rahul.getByRole('button', { name: 'Escalate' })).toBeVisible()
  await rahul.getByRole('tab', { name: 'History' }).click()
  await expect(rahul.getByRole('list', { name: 'History' })).toContainText('Call the hotel directly.')
})

test('the escalation manager resolves a ticket, and the agency sees it', async ({ browser }) => {
  const subject = `Hotel refuses our guest, ${runLabel()}`
  const layla = await signIn(browser, 'Layla')
  await layla.getByRole('navigation').getByRole('link', { name: 'Tickets', exact: true }).click()
  await layla.getByRole('button', { name: 'New ticket' }).click()
  await layla.getByLabel('Subject').fill(subject)
  await layla.getByLabel('Details').fill('They say the booking does not exist.')
  await layla.getByRole('button', { name: 'Raise ticket' }).click()
  await expect(layla.getByRole('heading', { level: 1, name: subject })).toBeVisible()

  const anita = await signIn(browser, 'Anita')
  await anita.goto(new URL(layla.url()).pathname.replace('/agency/', '/ops/'))
  await anita.getByRole('button', { name: 'Escalate' }).click()
  await anita.getByLabel('Reason').fill('Needs a manager')
  await anita.getByRole('dialog').getByRole('button', { name: 'Escalate' }).click()
  await expect(anita.getByRole('region', { name: 'Escalation' })).toContainText('Waiting for the escalation desk')

  const esha = await signIn(browser, 'Esha')
  await esha.goto('/ops/escalations')
  await esha.getByRole('link', { name: subject }).click()
  await expect(esha.getByRole('heading', { level: 1, name: subject })).toBeVisible()
  await esha.getByRole('button', { name: 'Accept' }).click()
  await esha.getByRole('button', { name: 'Resolve' }).click()
  await esha.getByRole('dialog').getByRole('button', { name: 'Resolve' }).click()
  await expect(esha.getByRole('button', { name: 'Close ticket' })).toBeVisible()
  await expect(layla.getByText('Resolved', { exact: true }).first()).toBeVisible()
  await expect(layla.getByText('Needs a manager')).toHaveCount(0)
})
