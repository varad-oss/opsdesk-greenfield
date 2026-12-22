import { expect, test } from '@playwright/test'
import { runLabel, signIn } from '../support'

// Journey B (02_PS_TRACEABILITY_MATRIX.md): an urgent case lands with a named owner and a one-line reason.
test('an urgent Dubai ticket goes to Anita by itself, says why, and can be reassigned', async ({ browser }) => {
  const subject = `Guest arriving tonight, hotel says no reservation, ${runLabel()}`
  const anita = await signIn(browser, 'Anita')
  await anita.goto('/ops/mine')
  await expect(anita.getByRole('heading', { level: 1, name: 'My queue' })).toBeVisible()

  const layla = await signIn(browser, 'Layla')
  await layla.getByRole('navigation').getByRole('link', { name: 'Tickets', exact: true }).click()
  await layla.getByRole('button', { name: 'New ticket' }).click()
  await layla.getByLabel('Subject').fill(subject)
  await layla.getByLabel('Details').fill('Please fix this at once.')
  await layla.getByLabel('Booking reference (optional)').fill('TBOH-430115')
  await layla.getByRole('button', { name: 'Raise ticket' }).click()
  await expect(layla.getByRole('heading', { level: 1, name: subject })).toBeVisible()

  // Anita does not reload.
  const row = anita.getByRole('row').filter({ hasText: subject })
  await expect(row).toContainText('P1')
  await row.getByRole('link').click()
  await expect(anita.getByText(/Middle East desk · P1 · Anita online · Omar offline/)).toBeVisible()
  await expect(anita.getByRole('region', { name: 'Details' })).toContainText('Anita')

  await anita.getByRole('button', { name: 'Reassign' }).click()
  await anita.getByLabel('Person').selectOption({ label: 'Omar (offline)' })
  await anita.getByRole('dialog').getByRole('button', { name: 'Assign', exact: true }).click()
  await expect(anita.getByRole('dialog')).toHaveCount(0)
  await expect(anita.getByRole('region', { name: 'Details' })).toContainText('Omar')

  await anita.getByRole('link', { name: 'Browse' }).click()
  await expect(anita.getByRole('row').filter({ hasText: subject })).toContainText('Omar')
})
