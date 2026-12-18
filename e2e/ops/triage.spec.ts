import { type Browser, expect, test } from '@playwright/test'

async function signIn(browser: Browser, name: string) {
  const page = await (await browser.newContext({ baseURL: 'http://localhost:5173' })).newPage()
  await page.goto('/login')
  await page.getByRole('button', { name }).click()
  await expect(page.getByRole('banner')).toContainText(name)
  return page
}

// Thin slice (contract section 18, I1): what the assistant cannot finish reaches the operations team.
test('a ticket the assistant raises appears in open triage, and an agent takes it to resolved', async ({ browser }) => {
  // The first agent turn on a fresh server loads the embedding model (a download in CI).
  test.setTimeout(150_000)
  const anita = await signIn(browser, 'Anita')
  await anita.goto('/ops/triage')
  const raised = anita
    .getByRole('row')
    .filter({ hasText: 'TBOH-421664' })
    .filter({ has: anita.getByText('Assistant', { exact: true }) })
  await expect(anita.getByRole('link', { name: /Airspace closure/ })).toBeVisible()
  const before = await raised.count()

  const priya = await signIn(browser, 'Priya')
  await priya.goto('/agency/assist')
  await priya.getByRole('button', { name: 'New conversation' }).click()
  await priya.getByLabel('Message').fill('Pls check reconfirmation status for TBOH-421664.')
  await priya.getByRole('button', { name: 'Send' }).click()

  // Anita does not reload: the live stream brings the ticket in, newest first.
  await expect(raised).toHaveCount(before + 1, { timeout: 120_000 })
  await expect(raised.first()).toContainText('Monsoon Trails')
  await raised.first().getByRole('link').click()

  const details = anita.getByRole('region', { name: 'Details' })
  await expect(details).toContainText('Nobody yet')
  await expect(anita.getByRole('heading', { name: 'Agent brief' })).toBeVisible()
  await anita.getByRole('button', { name: 'Assign to me' }).click()
  await expect(details).not.toContainText('Nobody yet')

  await anita.getByLabel('Reply to the agency').fill('The hotel confirms the booking.')
  await anita.getByRole('button', { name: 'Send reply' }).click()
  await expect(anita.getByRole('list', { name: 'Conversation' })).toContainText('The hotel confirms the booking.')

  await anita.getByRole('button', { name: 'Resolve' }).click()
  await anita.getByRole('dialog').getByLabel('Reason (optional)').fill('Reconfirmed by phone')
  await anita.getByRole('dialog').getByRole('button', { name: 'Resolve' }).click()
  await expect(anita.getByRole('button', { name: 'Close ticket' })).toBeVisible()
  await anita.getByRole('tab', { name: 'History' }).click()
  await expect(anita.getByRole('list', { name: 'History' })).toContainText('Reconfirmed by phone')
})
