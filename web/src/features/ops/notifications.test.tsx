import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { beforeEach, expect, test } from 'vitest'
import { resetCases } from '@/api/fixtures/cases/handlers'
import { resetNotifications } from '@/api/fixtures/platform/handlers'
import { server } from '@/mocks/server'
import { openAs } from './testing'

beforeEach(() => {
  resetCases()
  resetNotifications()
})

test('a notification opens its ticket and is then read', async () => {
  openAs('usr_anita', '/ops/mine')
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: 'Notifications, 1 unread' }))
  await user.click(await screen.findByRole('link', { name: /OD-10996 is assigned to you/ }))
  expect(await screen.findByRole('button', { name: 'Notifications' })).toBeInTheDocument()
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  expect(await screen.findByText('OD-10996')).toBeInTheDocument()
})

test('everything can be marked as read at once', async () => {
  openAs('usr_anita', '/ops/mine')
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: 'Notifications, 1 unread' }))
  await user.click(screen.getByRole('button', { name: 'Mark all as read' }))
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Mark all as read' })).not.toBeInTheDocument())
  expect(screen.getByRole('link', { name: /OD-10996 is assigned to you/ })).toBeInTheDocument()
})

test('a new notification shows up without a reload', async () => {
  let stream!: ReadableStreamDefaultController<Uint8Array>
  let items: object[] = []
  server.use(
    http.get('*/api/v1/events/stream', () =>
      new HttpResponse(new ReadableStream<Uint8Array>({ start: (c) => void (stream = c) }), {
        headers: { 'Content-Type': 'text/event-stream' },
      }),
    ),
    http.get('*/api/v1/notifications', () => HttpResponse.json({ items, next_cursor: null })),
  )
  openAs('usr_priya_mns', '/agency/tickets')
  const user = userEvent.setup()
  await user.click(await screen.findByRole('button', { name: 'Notifications' }))
  expect(await screen.findByText('Nothing yet')).toBeInTheDocument()
  items = [{ id: 'ntf_1', title: 'OD-10941 is resolved', body: 'Refund', link: null, created_at: new Date().toISOString(), read_at: null }]
  stream.enqueue(new TextEncoder().encode('id: e1\nevent: platform.notification.created\ndata: {}\n\n'))
  expect(await screen.findByText('OD-10941 is resolved')).toBeInTheDocument()
})

test('a list that cannot be loaded says so', async () => {
  server.use(http.get('*/api/v1/notifications', () => HttpResponse.json({ code: 'forbidden', detail: 'Not now', status: 403 }, { status: 403 })))
  openAs('usr_anita', '/ops/mine')
  await userEvent.setup().click(await screen.findByRole('button', { name: 'Notifications' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Not now')
})
