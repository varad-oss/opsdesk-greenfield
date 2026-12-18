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
