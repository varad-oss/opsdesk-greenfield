import { expect, test } from '@playwright/test'
import { runLabel, signIn } from '../support'

// Journey A (02_PS_TRACEABILITY_MATRIX.md): a new refund case shows the earlier contacts about the same booking.
test('a new refund ticket shows the two earlier contacts about its booking', async ({ browser }) => {
  const subject = `Kapoor refund still missing, ${runLabel()}`
  const priya = await signIn(browser, 'Priya')
  await priya.getByRole('navigation').getByRole('link', { name: 'Tickets', exact: true }).click()
  await priya.getByRole('button', { name: 'New ticket' }).click()
  await priya.getByLabel('Subject').fill(subject)
  await priya.getByLabel('Details').fill('Refund not received after nine days.')
  await priya.getByLabel('Booking reference (optional)').fill('TBOH-415907')
  await priya.getByRole('button', { name: 'Use “Refund status”' }).click()
  await priya.getByRole('button', { name: 'Raise ticket' }).click()
  await expect(priya.getByRole('heading', { level: 1, name: subject })).toBeVisible()

  // The refund is about a Phuket hotel, so the routing rules give it to Mei.
  const mei = await signIn(browser, 'Mei')
  await mei.goto('/ops/mine')
  await mei.getByRole('link', { name: subject }).click()
  const linked = mei.getByRole('region', { name: 'Linked tickets' })
  await expect(linked.getByRole('listitem').first()).toBeVisible()
  // Other tests raise tickets for this booking too, which can push the earlier ones off the short list.
  const showAll = linked.getByRole('button', { name: /^Show all/ })
  if (await showAll.isVisible()) await showAll.click()
  for (const number of ['OD-10941', 'OD-10988']) {
    const contact = linked.getByRole('listitem').filter({ hasText: number })
    // The background comparison may by now have found that one says the same thing.
    await expect(contact).toContainText(/Same booking|Possible duplicate/)
  }
  await linked.getByRole('link', { name: 'Kapoor refund has not arrived' }).click()
  await expect(mei.getByRole('heading', { level: 1, name: 'Kapoor refund has not arrived' })).toBeVisible()
})
