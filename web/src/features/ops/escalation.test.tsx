import { cleanup, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, expect, test } from 'vitest'
import { resetCases } from '@/api/fixtures/cases/handlers'
import { openAs } from './testing'

beforeEach(() => resetCases())

const closed = () => waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
const actions = () => within(screen.getByRole('group', { name: 'Ticket actions' }))

/** Anita escalates the overbooked hotel, then the page is closed. */
async function escalated(to?: string) {
  const user = openAs('usr_anita', '/ops/tickets/tkt_10996')
  await user.click(await screen.findByRole('button', { name: 'Escalate' }))
  const dialog = within(await screen.findByRole('dialog'))
  expect(dialog.getByRole('button', { name: 'Escalate' })).toBeDisabled() // a reason is needed
  await user.type(dialog.getByLabelText('Reason'), 'The hotel does not answer')
  if (to) {
    await dialog.findByRole('option', { name: to })
    await user.selectOptions(dialog.getByLabelText('Send to'), to)
  }
  await user.click(dialog.getByRole('button', { name: 'Escalate' }))
  await closed()
  return user
}

test('an agent hands a ticket to the escalation manager and sees why and to whom', async () => {
  await escalated('Esha')
  const notice = await screen.findByRole('region', { name: 'Escalation' })
  expect(await within(notice).findByText('The hotel does not answer')).toBeInTheDocument()
  expect(await within(notice).findByText(/Waiting for Esha/)).toBeInTheDocument()
  expect(actions().queryAllByRole('button')).toEqual([])
  expect(screen.queryByRole('link', { name: 'Escalations' })).not.toBeInTheDocument()
})

test('only people who can take an escalation are offered', async () => {
  const user = openAs('usr_anita', '/ops/tickets/tkt_10996')
  await user.click(await screen.findByRole('button', { name: 'Escalate' }))
  const list = within(await screen.findByLabelText('Send to'))
  expect(await list.findByRole('option', { name: 'Esha' })).toBeInTheDocument()
  expect(list.getByRole('option', { name: 'Anyone on the escalation desk' })).toBeInTheDocument()
  expect(list.queryByRole('option', { name: 'Mei' })).not.toBeInTheDocument()
})

test('the manager accepts an escalation from the queue and resolves it', async () => {
  await escalated()
  cleanup()
  const user = openAs('usr_esha', '/ops/escalations')
  const row = (await screen.findByRole('link', { name: /overbooked for tonight/ })).closest('tr')!
  expect(within(row).getByText('The hotel does not answer')).toBeInTheDocument()
  expect(await within(row).findByText('From Anita')).toBeInTheDocument()
  await user.click(within(row).getByRole('button', { name: 'Accept' }))
  expect(await within(row).findByText('Accepted by Esha')).toBeInTheDocument()

  await user.click(screen.getByRole('link', { name: /overbooked for tonight/ }))
  await user.click(await screen.findByRole('button', { name: 'Resolve' }))
  const dialog = within(await screen.findByRole('dialog'))
  await user.type(dialog.getByLabelText('Note (optional)'), 'Guest moved next door')
  await user.click(dialog.getByRole('button', { name: 'Resolve' }))
  await closed()
  expect(await actions().findByRole('button', { name: 'Close ticket' })).toBeInTheDocument()
  await user.click(screen.getByRole('link', { name: 'Escalations' }))
  expect(await screen.findByText('No open escalations')).toBeInTheDocument()
})

test('the manager can return an escalation to its desk', async () => {
  await escalated('Esha')
  cleanup()
  const user = openAs('usr_esha', '/ops/tickets/tkt_10996')
  expect(await screen.findByRole('button', { name: 'Accept' })).toBeInTheDocument()
  expect(actions().queryByRole('button', { name: 'Resolve' })).not.toBeInTheDocument() // only after accepting
  await user.click(actions().getByRole('button', { name: 'Return to desk' }))
  await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Return to desk' }))
  await closed()
  expect(await actions().findByRole('button', { name: 'Escalate' })).toBeInTheDocument()
  expect(screen.queryByRole('region', { name: 'Escalation' })).not.toBeInTheDocument()
})
