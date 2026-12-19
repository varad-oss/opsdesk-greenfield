import { render, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { expect, test, vi } from 'vitest'
import { server } from '@/mocks/server'
import { useSse } from './sse'

function Probe({ onEvent }: { onEvent: (data: { n: number }) => void }) {
  useSse('/api/v1/events/stream', { 'cases.ticket.created': onEvent })
  return null
}

test('a stream the server closes is reopened after the last event received', async () => {
  const lastIds: (string | null)[] = []
  server.use(
    http.get('*/api/v1/events/stream', ({ request }) => {
      lastIds.push(request.headers.get('Last-Event-ID'))
      const n = lastIds.length
      return new HttpResponse(`id: evt_${n}\nevent: cases.ticket.created\ndata: {"n":${n}}\n\n`, {
        headers: { 'Content-Type': 'text/event-stream' },
      })
    }),
  )
  const onEvent = vi.fn()
  const { unmount } = render(<Probe onEvent={onEvent} />)
  await waitFor(() => expect(onEvent).toHaveBeenCalledWith({ n: 2 }), { timeout: 4000 })
  unmount()
  expect(lastIds.slice(0, 2)).toEqual([null, 'evt_1'])
})

test('components that listen to the same stream share one connection, until the last one leaves', async () => {
  let opened = 0
  let aborted = 0
  let stream!: ReadableStreamDefaultController<Uint8Array>
  server.use(
    http.get('*/api/v1/events/stream', ({ request }) => {
      opened += 1
      request.signal.addEventListener('abort', () => (aborted += 1))
      return new HttpResponse(new ReadableStream<Uint8Array>({ start: (c) => void (stream = c) }), {
        headers: { 'Content-Type': 'text/event-stream' },
      })
    }),
  )
  const send = (n: number) =>
    stream.enqueue(new TextEncoder().encode(`id: e${n}\nevent: cases.ticket.created\ndata: {"n":${n}}\n\n`))
  const [first, second] = [vi.fn(), vi.fn()]
  const a = render(<Probe onEvent={first} />)
  const b = render(<Probe onEvent={second} />)
  await waitFor(() => expect(stream).toBeDefined())
  send(1)
  await waitFor(() => expect(second).toHaveBeenCalledWith({ n: 1 }))
  expect(first).toHaveBeenCalledWith({ n: 1 })

  a.unmount()
  send(2)
  await waitFor(() => expect(second).toHaveBeenCalledWith({ n: 2 }))
  expect(first).toHaveBeenCalledTimes(1)
  expect([opened, aborted]).toEqual([1, 0])
  b.unmount()
  await waitFor(() => expect(aborted).toBe(1))
})
