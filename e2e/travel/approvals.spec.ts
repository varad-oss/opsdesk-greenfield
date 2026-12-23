import { expect, test } from '@playwright/test'
import { signIn } from '../support'

test('a manager can identify the flagship refund and open its ticket without deciding it', async ({ browser }) => {
  const manager = await signIn(browser, 'Esha')
  await manager.goto('/ops/approvals')
  const ticket = manager.getByRole('link', { name: 'Open ticket OD-10890', exact: true })
  await expect(ticket).toBeVisible()
  await expect(manager.getByText('Merlion Path Holidays', { exact: true })).toBeVisible()
  await expect(manager.getByRole('region', { name: 'Quote details' }).filter({ hasText: 'TBOH-460000' }))
    .toContainText('60,000')
  await expect(manager.locator('body')).not.toContainText(/\b(?:agy|tkt|opn|cns|apr)_/, { useInnerText: true })
  await ticket.click()
  await expect(manager).toHaveURL(/\/ops\/tickets\/tkt_10890$/)
  await expect(manager.getByText('Approve the Singapore hotel refund', { exact: true }).first()).toBeVisible()
  await manager.context().close()
})
