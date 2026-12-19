import { type Browser, expect, test } from '@playwright/test'

async function signIn(browser: Browser, name: string) {
  const page = await (await browser.newContext({ baseURL: 'http://localhost:5173' })).newPage()
  await page.goto('/login')
  await page.getByRole('button', { name }).click()
  await expect(page.getByRole('banner')).toContainText(name)
  return page
}

// Thin slice (contract section 18, I1): what the assistant cannot finish reaches the operations team. The assistant
// routes its ticket, so it goes to the desk's agent rather than waiting in triage.
test('a ticket the assistant raises appears in the open queue of its agent, who resolves it', async ({ browser }) => {
  // The first agent turn on a fresh server loads the embedding model (a download in CI).
  test.setTimeout(150_000)
  const mei = await signIn(browser, 'Mei')
  await mei.goto('/ops/mine')
  const raised = mei
    .getByRole('row')
    .filter({ hasText: 'TBOH-415907' })
    .filter({ has: mei.getByText('Assistant', { exact: true }) })
  await expect(mei.getByRole('link', { name: /Kapoor refund has not arrived/ })).toBeVisible()
  const before = await raised.count()

  const priya = await signIn(browser, 'Priya')
  await priya.goto('/agency/assist')
  await priya.getByRole('button', { name: 'New conversation' }).click()
  await priya.getByLabel('Message').fill('Where is our Kapoor refund RF-77120?')
  await priya.getByRole('button', { name: 'Send' }).click()

  // Mei does not reload: the live stream brings the ticket in, newest first.
  await expect(raised).toHaveCount(before + 1, { timeout: 120_000 })
  await expect(raised.first()).toContainText('Monsoon Trails')
  await raised.first().getByRole('link').click()

  const details = mei.getByRole('region', { name: 'Details' })
  await expect(details).toContainText('Mei')
  await expect(mei.getByRole('heading', { name: 'Agent brief' })).toBeVisible()

  await mei.getByLabel('Reply to the agency').fill('The refund arrives on Monday.')
  await mei.getByRole('button', { name: 'Send reply' }).click()
  await expect(mei.getByRole('list', { name: 'Conversation' })).toContainText('The refund arrives on Monday.')

  await mei.getByRole('button', { name: 'Resolve' }).click()
  await mei.getByRole('dialog').getByLabel('Reason (optional)').fill('Refund confirmed by the hotel')
  await mei.getByRole('dialog').getByRole('button', { name: 'Resolve' }).click()
  await expect(mei.getByRole('button', { name: 'Close ticket' })).toBeVisible()
  await mei.getByRole('tab', { name: 'History' }).click()
  await expect(mei.getByRole('list', { name: 'History' })).toContainText('Refund confirmed by the hotel')
})
