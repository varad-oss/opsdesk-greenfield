import { screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { beforeEach, expect, test } from 'vitest'
import { resetCases } from '@/api/fixtures/cases/handlers'
import { demoTickets, ticket as newTicket } from '@/api/fixtures/cases/tickets'
import { resetPresence } from '@/api/fixtures/iam/handlers'
import { server } from '@/mocks/server'
import { openAs } from './testing'

beforeEach(() => {
  resetCases()
  resetPresence()
})

const openAssign = async (path: string, name: string) => {
  const user = openAs('usr_anita', path)
  await user.click(await screen.findByRole('button', { name }))
  return { user, dialog: await screen.findByRole('dialog', { name: 'Assign ticket' }) }
}
const details = () => screen.getByRole('region', { name: 'Details' })
const closed = () => waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

test('a ticket can be given to a colleague, and the list says who is there', async () => {
  const { user, dialog } = await openAssign('/ops/tickets/tkt_11007', 'Assign')
  const people = within(dialog).getByLabelText('Person')
  expect(await within(people).findByRole('option', { name: 'Omar (offline)' })).toBeInTheDocument()
  expect(within(people).queryByRole('option', { name: /Priya/ })).not.toBeInTheDocument()
  await user.selectOptions(people, 'Mei (online)')
  await user.click(within(dialog).getByRole('button', { name: 'Assign' }))
  await closed()
  expect(await within(details()).findByText('Mei')).toBeInTheDocument()
})

test('an assigned ticket can be reassigned by the rules or put back in triage', async () => {
  const { user, dialog } = await openAssign('/ops/tickets/tkt_10988', 'Reassign')
  await user.click(within(dialog).getByRole('button', { name: 'Put back in triage' }))
  await closed()
  expect(await within(details()).findByText('Nobody yet')).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Assign' }))
  await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Route by the rules' }))
  await closed()
  expect(await within(details()).findByText('Mei')).toBeInTheDocument()
})

test('a refused assignment says why', async () => {
  const detail = 'A resolved ticket cannot be assigned.'
  server.use(
    http.post('*/api/v1/tickets/:id/route', () =>
      HttpResponse.json({ code: 'conflict', detail, status: 409, title: detail }, { status: 409 }),
    ),
  )
  const { user, dialog } = await openAssign('/ops/tickets/tkt_11007', 'Assign')
  await user.click(within(dialog).getByRole('button', { name: 'Route by the rules' }))
  expect(await within(dialog).findByRole('alert')).toHaveTextContent(detail)
})

test('a finished ticket cannot be assigned', async () => {
  openAs('usr_anita', '/ops/tickets/tkt_10941')
  expect(await screen.findByRole('button', { name: 'Close ticket' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /ssign/ })).not.toBeInTheDocument()
})

test('tickets can be browsed all at once, by region and by type, with how many each holds', async () => {
  const invoice = newTicket(11030, {
    title: 'Send the invoice for last month',
    agency_id: 'agy_mns',
    requester_id: 'usr_priya_mns',
    intent_code: 'invoice_request',
  })
  resetCases([...demoTickets(), invoice]) // no booking, so no region
  const user = openAs('usr_anita', '/ops/browse')
  const picker = await screen.findByLabelText('Show tickets for')
  await waitFor(() => expect(picker).toHaveDisplayValue('All tickets (5)')) // the resolved ticket is not counted
  expect(within(picker).getAllByRole('option')[0]).toHaveTextContent('All tickets (5)')
  expect(await screen.findByRole('link', { name: /overbooked for tonight/ })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: /delayed Phuket refund/ })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: /invoice for last month/ })).toBeInTheDocument()

  await user.selectOptions(picker, 'Middle East (2)')
  const mine = (await screen.findByRole('link', { name: /overbooked for tonight/ })).closest('tr')!
  expect(await within(mine).findByText('Anita')).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: /Phuket refund/ })).not.toBeInTheDocument()

  await user.selectOptions(picker, 'Refund status (2)')
  expect(await screen.findByRole('link', { name: /delayed Phuket refund/ })).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: /overbooked for tonight/ })).not.toBeInTheDocument()

  await user.selectOptions(picker, 'Global, all regions (5)')
  expect(await screen.findByRole('link', { name: /invoice for last month/ })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: /delayed Phuket refund/ })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: /overbooked for tonight/ })).toBeInTheDocument()

  await user.selectOptions(picker, 'Europe (0)')
  expect(await screen.findByText('No unfinished tickets here')).toBeInTheDocument()
})

test('Browse can include resolved and closed tickets, and keeps the choice in the address', async () => {
  const user = openAs('usr_anita', '/ops/browse')
  const picker = await screen.findByLabelText('Show tickets for')
  await waitFor(() => expect(picker).toHaveDisplayValue('All tickets (4)'))
  expect(screen.queryByRole('link', { name: /Lotus Bay for the Kapoor family/ })).not.toBeInTheDocument()

  await user.click(screen.getByRole('checkbox', { name: 'Include resolved and closed' }))
  await waitFor(() => expect(picker).toHaveDisplayValue('All tickets (5)'))
  expect(await screen.findByRole('link', { name: /Lotus Bay for the Kapoor family/ })).toBeInTheDocument()

  // Changing the view keeps the switch on.
  await user.selectOptions(picker, await within(picker).findByRole('option', { name: /^Southeast Asia \(/ }))
  expect(await screen.findByRole('link', { name: /Lotus Bay for the Kapoor family/ })).toBeInTheDocument()
  expect(screen.getByRole('checkbox', { name: 'Include resolved and closed' })).toBeChecked()
})

test('staff say whether they are available, agencies have no such choice', async () => {
  const user = openAs('usr_anita', '/ops/triage')
  const status = await screen.findByLabelText('Your status')
  await waitFor(() => expect(status).toHaveDisplayValue('Online'))
  await user.selectOptions(status, 'Away')
  await waitFor(() => expect(status).toHaveDisplayValue('Away'))
  await user.click(screen.getByRole('link', { name: 'My queue' }))
  expect(screen.getByLabelText('Your status')).toHaveDisplayValue('Away')
})

test('an agency user has no status to set', async () => {
  openAs('usr_priya_mns', '/agency/tickets')
  await screen.findByRole('button', { name: 'New ticket' })
  expect(screen.queryByLabelText('Your status')).not.toBeInTheDocument()
})
