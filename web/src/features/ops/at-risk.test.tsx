import { screen, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { beforeEach, expect, test } from 'vitest'
import { resetCases } from '@/api/fixtures/cases/handlers'
import { server } from '@/mocks/server'
import { openAs } from './testing'

beforeEach(() => resetCases())

test('At risk shows late and nearly late tickets with their owner, and nothing else', async () => {
  const user = openAs('usr_anita', '/ops/triage')
  await user.click(await screen.findByRole('link', { name: 'At risk' }))
  expect(await screen.findByRole('heading', { level: 1, name: 'At risk' })).toBeInTheDocument()
  const late = (await screen.findByRole('link', { name: /overbooked for tonight/ })).closest('tr')!
  expect(within(late).getByText(/Past due/)).toBeInTheDocument()
  expect(await within(late).findByText('Anita')).toBeInTheDocument()
  for (const row of within(screen.getByRole('table')).getAllByRole('row').slice(1)) {
    expect(row).toHaveTextContent(/At risk|Past due/)
  }
})

test.each(['sla.ticket.at_risk', 'sla.ticket.breached'])('the list is read again after %s', async (type) => {
  let reads = 0
  server.use(
    http.get('*/api/v1/views/at_risk', () => {
      reads += 1
      return HttpResponse.json({ items: [], next_cursor: null })
    }),
    http.get('*/api/v1/events/stream', async () => {
      await new Promise((resolve) => setTimeout(resolve, 100))
      const event = { id: 'evt_1', type, subject: 'tkt_10996', data: {} }
      return new HttpResponse(`id: evt_1\nevent: ${type}\ndata: ${JSON.stringify(event)}\n\n`, {
        headers: { 'Content-Type': 'text/event-stream' },
      })
    }),
  )
  openAs('usr_anita', '/ops/at-risk')
  expect(await screen.findByText('Nothing is at risk')).toBeInTheDocument()
  await expect.poll(() => reads, { timeout: 2000 }).toBeGreaterThan(1)
})
