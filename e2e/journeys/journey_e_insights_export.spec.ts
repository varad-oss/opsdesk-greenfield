import { readFile } from 'node:fs/promises'
import { expect, test } from '@playwright/test'
import { runLabel, signIn } from '../support'

// Journey E, part 1 (02_PS_TRACEABILITY_MATRIX.md): a lead sees a top theme, opens its tickets, and links it to
// product work.
test('a lead finds a theme, opens its tickets and links it to product work', async ({ browser }) => {
  const subject = `Need a GST invoice, ${runLabel()}`
  const wei = await signIn(browser, 'Wei')
  await wei.getByRole('navigation').getByRole('link', { name: 'Tickets', exact: true }).click()
  await wei.getByRole('button', { name: 'New ticket' }).click()
  await wei.getByLabel('Subject').fill(subject)
  await wei.getByLabel('Details').fill('Please send the tax invoice for our last booking.')
  await wei.getByRole('button', { name: 'Raise ticket' }).click()
  await expect(wei.getByRole('heading', { level: 1, name: subject })).toBeVisible()

  const vikram = await signIn(browser, 'Vikram')
  await vikram.getByRole('link', { name: 'Insights' }).click()
  const themes = vikram.getByRole('list', { name: 'Themes this week' })
  await expect(themes.getByRole('button', { name: /refund delay/i })).toBeVisible()

  // The list changes by itself when the job has sorted the new ticket.
  await vikram.getByRole('button', { name: 'Update themes' }).click()
  await themes.getByRole('button', { name: /Invoice request/ }).click()
  await expect(vikram.getByRole('link', { name: subject })).toBeVisible()

  const key = `PAY-${Date.now().toString(36).toUpperCase()}`
  await vikram.getByRole('button', { name: /Link product work|Change link/ }).click()
  await vikram.getByLabel('Issue key or web address').fill(key)
  await vikram.getByRole('button', { name: 'Save link' }).click()
  await expect(vikram.getByText(`Jira: ${key}`)).toBeVisible()
  await vikram.reload()
  await expect(vikram.getByText(`Jira: ${key}`)).toBeVisible()

  await vikram.getByRole('link', { name: subject }).click()
  await expect(vikram.getByRole('heading', { level: 1, name: subject })).toBeVisible()
})

// Journey E, part 2: a large export streams. The 60,000-row timing is in the README; this checks the download itself.
test('a lead exports every ticket, and an agent only their own', async ({ browser }) => {
  const download = async (name: string, format: 'CSV' | 'NDJSON') => {
    const page = await signIn(browser, name)
    await page.getByRole('link', { name: 'Exports' }).click()
    await page.getByRole('radio', { name: new RegExp(`^${format}`) }).check()
    const started = page.waitForEvent('download')
    await page.getByRole('button', { name: 'Download tickets' }).click()
    const file = await started
    expect(file.suggestedFilename()).toContain(`.${format.toLowerCase()}`)
    return readFile(await file.path(), 'utf8')
  }
  const everything = await download('Vikram', 'CSV')
  expect(everything.split('\r\n')[0]).toContain('ticket_number,id,agency_id')
  for (const number of ['OD-10941', 'OD-11002', 'OD-11007']) expect(everything).toContain(number)

  const own = (await download('Mei', 'NDJSON')).trim().split('\n').map((line) => JSON.parse(line))
  expect(own.map((ticket) => ticket.ticket_number)).toContain('OD-11011')
  expect(new Set(own.map((ticket) => ticket.assignee_id))).toEqual(new Set(['usr_mei']))
})
