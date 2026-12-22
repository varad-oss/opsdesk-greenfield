import { expect, type Page, test } from '@playwright/test'
import { runLabel, signIn } from '../support'

const inbox = (page: Page) => page.getByRole('heading', { level: 1, name: 'Supplier inbox' })

// Journey C (02_PS_TRACEABILITY_MATRIX.md): a supplier thread keeps its recipients after the case moves.
test('a hotel conversation keeps its recipients when the ticket changes hands', async ({ browser }) => {
  const stamp = runLabel()
  const ticket = `Guest wants a quiet room, ${stamp}`
  const thread = `Room request, ${stamp}`
  const question = `Can you move the guest away from the lift? ${stamp}`
  const answer = `Moved to room 1204. ${stamp}`

  const layla = await signIn(browser, 'Layla')
  await layla.getByRole('navigation').getByRole('link', { name: 'Tickets', exact: true }).click()
  await layla.getByRole('button', { name: 'New ticket' }).click()
  await layla.getByLabel('Subject').fill(ticket)
  await layla.getByLabel('Details').fill('The guest is a light sleeper.')
  await layla.getByRole('button', { name: 'Raise ticket' }).click()
  await expect(layla.getByRole('heading', { level: 1, name: ticket })).toBeVisible()
  const ticketPath = new URL(layla.url()).pathname.replace('/agency/', '/ops/')

  const anita = await signIn(browser, 'Anita')
  await anita.goto(ticketPath)
  await anita.getByRole('tab', { name: 'Side conversations' }).click()
  await anita.getByRole('button', { name: 'New conversation' }).click()
  await anita.getByLabel('Subject').fill(thread)
  await anita.getByRole('combobox', { name: 'Supplier', exact: true }).selectOption('sup_lotus_bay')
  await anita.getByLabel('First message').fill(question)
  await anita.getByRole('button', { name: 'Open conversation' }).click()
  const recipients = anita.getByText(/^Recipients · /)
  await expect(recipients).toContainText('Lotus Bay')
  const before = (await recipients.textContent()) ?? ''

  // The ticket moves to somebody else.
  await anita.getByRole('button', { name: /^(Assign|Reassign)$/ }).click()
  await anita.getByLabel('Person').selectOption({ label: 'Mei (online)' })
  await anita.getByRole('dialog').getByRole('button', { name: 'Assign', exact: true }).click()
  await expect(anita.getByRole('region', { name: 'Details' })).toContainText('Mei')

  const mei = await signIn(browser, 'Mei')
  await mei.goto(ticketPath)
  await mei.getByRole('tab', { name: 'Side conversations' }).click()
  await mei.getByRole('button', { name: thread }).click()
  await expect(mei.getByText(/^Recipients · /)).toHaveText(before)
  await expect(mei.getByText(question)).toBeVisible()

  // The hotel still has the thread, with the same recipients, and answers it.
  const lotus = await signIn(browser, 'Lotus Bay')
  await lotus.goto('/supplier/inbox')
  await lotus.getByRole('link', { name: thread }).click()
  await expect(lotus.getByRole('heading', { level: 1, name: thread })).toBeVisible()
  await expect(lotus.getByText(/^Recipients · /)).toHaveText(before)
  await lotus.getByLabel('Reply', { exact: true }).fill(answer)
  await lotus.getByRole('button', { name: 'Send reply' }).click()
  await expect(lotus.getByText(answer)).toBeVisible()

  await mei.reload()
  await mei.getByRole('tab', { name: 'Side conversations' }).click()
  await mei.getByRole('button', { name: thread }).click()
  await expect(mei.getByText(answer)).toBeVisible()

  // Another hotel and the agency see none of it.
  const azure = await signIn(browser, 'Azure Creek')
  await azure.goto('/supplier/inbox')
  await expect(inbox(azure)).toBeVisible()
  await expect(azure.getByText(/\d+ awaiting your reply/)).toBeVisible()
  await expect(azure.getByText(thread)).toHaveCount(0)
  await layla.reload()
  await expect(layla.getByRole('heading', { level: 1, name: ticket })).toBeVisible()
  await expect(layla.getByText('The guest is a light sleeper.')).toBeVisible()
  await expect(layla.getByText(answer)).toHaveCount(0)
  await expect(layla.getByText(thread)).toHaveCount(0)
})
