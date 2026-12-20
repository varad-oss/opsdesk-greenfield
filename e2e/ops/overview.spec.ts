import { expect, test } from '@playwright/test'
import { signIn } from '../support'

test('a lead sees the counts of the live queues', async ({ browser }) => {
  const vikram = await signIn(browser, 'Vikram')
  await vikram.getByRole('navigation').getByRole('link', { name: 'Overview' }).click()
  await expect(vikram.getByRole('heading', { level: 1, name: 'Overview' })).toBeVisible()
  const atRisk = vikram.getByRole('group', { name: 'At risk' })
  await expect(atRisk).toContainText(/[1-9]/) // the demo tickets start with some

  // No evaluation ran on this server, so there are no numbers to show.
  await expect(vikram.getByText('The assistant has not been evaluated yet')).toBeVisible()

  await atRisk.getByRole('link').click()
  await expect(vikram.getByRole('heading', { level: 1, name: 'At risk' })).toBeVisible()
  await expect(vikram.getByRole('table').getByRole('link').first()).toBeVisible()
})
