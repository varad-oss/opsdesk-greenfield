import { screen, waitFor, within } from '@testing-library/react'
import { beforeEach, expect, test } from 'vitest'
import { resetCases } from '@/api/fixtures/cases/handlers'
import { ticket } from '@/api/fixtures/cases/tickets'
import { openAs } from './testing'

const mine = { title: 'Late check-in', agency_id: 'agy_mns', requester_id: 'usr_priya_mns' }
beforeEach(() => resetCases([ticket(1, { ...mine, status: 'resolved' }), ticket(2, { ...mine, status: 'open' })]))

test('an agency rates a resolved ticket and can change the rating', async () => {
  const user = openAs('usr_priya_mns', '/agency/tickets/tkt_1')
  const form = within(await screen.findByRole('form', { name: 'How did we do?' }))
  expect(form.getByRole('button', { name: 'Send rating' })).toBeDisabled()
  await user.click(form.getByRole('radio', { name: '4' }))
  await user.type(form.getByLabelText('Comment (optional)'), 'Quick answer')
  await user.click(form.getByRole('button', { name: 'Send rating' }))
  expect(await screen.findByText('You rated this 4 out of 5')).toBeInTheDocument()
  expect(screen.getByText('Quick answer')).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Change rating' }))
  await user.click(screen.getByRole('radio', { name: '5' }))
  await user.click(screen.getByRole('button', { name: 'Send rating' }))
  expect(await screen.findByText('You rated this 5 out of 5')).toBeInTheDocument()
})

test('an open ticket has no rating form', async () => {
  openAs('usr_priya_mns', '/agency/tickets/tkt_2')
  expect(await screen.findByLabelText('Message to the operations team')).toBeInTheDocument()
  expect(screen.queryByRole('form', { name: 'How did we do?' })).not.toBeInTheDocument()
})

test('staff see the rating but cannot give one', async () => {
  const token = { Authorization: 'Bearer mock.usr_priya_mns', 'Content-Type': 'application/json' }
  const body = JSON.stringify({ score: 2, comment: 'Slow' })
  await fetch('http://localhost:8000/api/v1/tickets/tkt_1/rating', { method: 'PUT', headers: token, body })
  openAs('usr_anita', '/ops/tickets/tkt_1')
  expect(await screen.findByText('The agency rated this 2 out of 5')).toBeInTheDocument()
  expect(screen.getByText('Slow')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /rating/i })).not.toBeInTheDocument()
})

test('a saved reply fills in the ticket, keeps what was typed, and is sent like any reply', async () => {
  resetCases([ticket(3, { ...mine, status: 'open', booking_ref: 'TBOH-415907' })])
  const user = openAs('usr_anita', '/ops/tickets/tkt_3')
  const reply = await screen.findByLabelText('Reply to the agency')
  await user.type(reply, 'Good morning.')
  await waitFor(() => expect(screen.getByLabelText('Insert a saved reply')).toBeEnabled())
  await user.selectOptions(screen.getByLabelText('Insert a saved reply'), 'We are looking into it')
  const written = (reply as HTMLTextAreaElement).value
  expect(written).toMatch(/^Good morning\.\n\n.*TBOH-415907/)
  expect(screen.getByLabelText('Insert a saved reply')).toHaveValue('')
  await user.click(screen.getByRole('button', { name: 'Send reply' }))
  expect(await within(screen.getByRole('list', { name: 'Conversation' })).findByText(/Good morning\./)).toBeInTheDocument()
})
