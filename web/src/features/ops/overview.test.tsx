import { screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { beforeEach, expect, test } from 'vitest'
import { F1_EVALS_LATEST } from '@/api/fixtures/agent/f1'
import { resetCases } from '@/api/fixtures/cases/handlers'
import { server } from '@/mocks/server'
import { openAs } from './testing'

beforeEach(() => resetCases())

const COUNTS = {
  open: 12,
  breached: 3,
  at_risk: 2,
  ok: 6,
  paused: 1,
  unassigned: 4,
}
const counts = (body: object = COUNTS) => http.get('*/api/v1/sla/summary', () => HttpResponse.json(body))
const evals = (body: object, status = 200) =>
  http.get('*/api/v1/agent/evals/latest', () => HttpResponse.json(body, { status }))
const tile = async (name: string) => within(await screen.findByRole('group', { name }))

test('a lead sees the deadline counts and opens the late tickets', async () => {
  server.use(counts())
  const user = openAs('usr_vikram', '/ops/triage')
  await user.click(await screen.findByRole('link', { name: 'Overview' }))
  expect((await tile('Past due')).getByText('3')).toBeInTheDocument()
  expect((await tile('At risk')).getByText('2')).toBeInTheDocument()
  expect((await tile('On time')).getByText('6')).toBeInTheDocument()
  expect((await tile('Paused')).getByText('1')).toBeInTheDocument()
  expect((await tile('In triage')).getByText('4')).toBeInTheDocument()
  expect(screen.getByText('12 unfinished tickets')).toBeInTheDocument()

  await user.click((await tile('Past due')).getByRole('link'))
  expect(await screen.findByRole('heading', { level: 1, name: 'At risk' })).toBeInTheDocument()
})

test('the assistant tiles come from the latest evaluation and say how it was run', async () => {
  server.use(counts(), evals({ ...F1_EVALS_LATEST, mode: 'live', hard_violations: { tenant_leak: 2 } }))
  openAs('usr_vikram', '/ops/overview')
  expect((await tile('Scenarios passed')).getByText('92%')).toBeInTheDocument()
  expect((await tile('Safety rules broken')).getByText('2')).toBeInTheDocument()
  expect((await tile('Cost per resolved case')).getByText(/3\.40/)).toBeInTheDocument()
  expect((await tile('Typical time')).getByText('21 s')).toBeInTheDocument()
  expect(screen.getByText(/12 test scenarios with a live model, not live tickets/)).toBeInTheDocument()
})

test('scripted answers call no model, so their cost and time are not shown as results', async () => {
  server.use(counts(), evals({ ...F1_EVALS_LATEST, mode: 'scripted' }))
  openAs('usr_vikram', '/ops/overview')
  expect((await tile('Scenarios passed')).getByText('92%')).toBeInTheDocument()
  expect(screen.getByText(/12 test scenarios with scripted answers/)).toBeInTheDocument()
  expect(screen.queryByRole('group', { name: 'Cost per resolved case' })).not.toBeInTheDocument()
  expect(screen.queryByRole('group', { name: 'Typical time' })).not.toBeInTheDocument()
  expect(screen.getByText('Cost and time need a run with a real model.')).toBeInTheDocument()
})

test.each([
  ['nothing was ever run', { code: 'not_found', title: 'Not found', detail: 'None', status: 404 }, 404],
  ['the API only has placeholder numbers', { ...F1_EVALS_LATEST, run_id: 'eval_stub', pass_rate: 1 }, 200],
])('no assistant numbers are shown when %s', async (_, body, status) => {
  server.use(counts(), evals(body, status))
  openAs('usr_vikram', '/ops/overview')
  expect(await screen.findByText('The assistant has not been evaluated yet')).toBeInTheDocument()
  expect(screen.queryByText('100%')).not.toBeInTheDocument()
  expect((await tile('Past due')).getByText('3')).toBeInTheDocument()
})

test('a failed count can be tried again', async () => {
  const failure = {
    type: 'about:blank',
    title: 'Down',
    status: 500,
    detail: 'Down',
    code: 'internal',
    trace_id: 't',
  }
  server.use(http.get('*/api/v1/sla/summary', () => HttpResponse.json(failure, { status: 500 })))
  const user = openAs('usr_vikram', '/ops/overview')
  const retry = await screen.findByRole('button', { name: 'Try again' }, { timeout: 5000 })
  server.use(counts())
  await user.click(retry)
  expect((await tile('Past due')).getByText('3')).toBeInTheDocument()
}, 10_000)

test('Overview is not offered to a desk agent', async () => {
  openAs('usr_anita', '/ops/triage')
  expect(await screen.findByRole('link', { name: 'At risk' })).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Overview' })).not.toBeInTheDocument()
})

test('the overview says the situation in one line and lists the most urgent tickets', async () => {
  server.use(counts())
  openAs('usr_vikram', '/ops/overview')
  expect(await screen.findByText('3 past due and 2 at risk. 4 tickets wait in triage.')).toBeInTheDocument()
  const urgent = await screen.findByRole('region', { name: 'Needs attention now' })
  const links = await within(urgent).findAllByRole('link')
  expect(links.some((link) => link.getAttribute('href')?.startsWith('/ops/tickets/'))).toBe(true)
  expect(within(urgent).getByRole('link', { name: 'See all at-risk tickets' })).toHaveAttribute('href', '/ops/at-risk')
})
