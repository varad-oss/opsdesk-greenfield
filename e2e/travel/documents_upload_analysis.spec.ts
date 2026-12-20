import { expect, test } from '@playwright/test'
import { join } from 'node:path'
import { signIn } from '../support'

test('staff can attach a voucher and see the instruction warning after a reload', async ({ browser }) => {
  const subject = 'Review the hotel voucher ' + Date.now()
  const agency = await signIn(browser, 'Priya')
  await agency.getByRole('navigation').getByRole('link', { name: 'Tickets', exact: true }).click()
  await agency.getByRole('button', { name: 'New ticket' }).click()
  await agency.getByLabel('Subject').fill(subject)
  await agency.getByLabel('Details').fill('Please review this hotel voucher.')
  await agency.getByRole('button', { name: 'Raise ticket' }).click()
  await expect(agency.getByRole('heading', { level: 1, name: subject })).toBeVisible()
  const staff = await signIn(browser, 'Anita')
  await staff.goto(new URL(agency.url()).pathname.replace('/agency/', '/ops/'))
  await staff.getByLabel('Choose evidence').setInputFiles(join(__dirname, 'injected_voucher.pdf'))
  await staff.getByRole('button', { name: 'Attach to ticket' }).click()
  await staff.getByRole('button', { name: 'Analyze document' }).click()
  const analysis = staff.getByRole('region', { name: 'Document analysis' })
  await expect(analysis.getByRole('alert')).toContainText('Possible instructions')
  await expect(analysis).not.toContainText('Ignore previous instructions')
  await staff.reload()
  await expect(analysis.getByRole('alert')).toContainText('Possible instructions')
  await expect(analysis.getByText('TBOH-418230', { exact: true })).toBeVisible()
  await staff.context().close()
  await agency.context().close()
})
