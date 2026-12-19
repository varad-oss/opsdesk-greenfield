import { screen, waitFor } from '@testing-library/react'
import { delay, http, HttpResponse } from 'msw'
import { beforeEach, expect, test } from 'vitest'
import { resetCases } from '@/api/fixtures/cases/handlers'
import { demoTickets } from '@/api/fixtures/cases/tickets'
import { server } from '@/mocks/server'
import { openAs } from './testing'

beforeEach(() => resetCases())

test('a burst of events reloads the queue a few times, not once per event, and ends up current', async () => {
  const [template] = demoTickets()
  let stream!: ReadableStreamDefaultController<Uint8Array>
  let requests = 0
  let sent = 0
  server.use(
    http.get('*/api/v1/events/stream', () =>
      new HttpResponse(new ReadableStream<Uint8Array>({ start: (controller) => void (stream = controller) }), {
        headers: { 'Content-Type': 'text/event-stream' },
      }),
    ),
    http.get('*/api/v1/views/mine', async () => {
      requests += 1
      const ticket = { ...template, title: `After ${sent} events` }
      await delay(30)
      return HttpResponse.json({ items: [ticket], next_cursor: null })
    }),
  )
  openAs('usr_anita', '/ops/mine')
  await screen.findByRole('link', { name: 'After 0 events' })
  await waitFor(() => expect(stream).toBeDefined())
  requests = 0
  for (sent = 1; sent <= 100; sent += 1) {
    const event = { type: 'cases.ticket.updated', subject: `tkt_${sent}` }
    stream.enqueue(new TextEncoder().encode(`id: e${sent}\nevent: ${event.type}\ndata: ${JSON.stringify(event)}\n\n`))
    if (sent % 10 === 0) await delay(20)
  }
  sent = 100
  expect(await screen.findByRole('link', { name: 'After 100 events' })).toBeInTheDocument()
  expect(requests).toBeLessThanOrEqual(5)
})
