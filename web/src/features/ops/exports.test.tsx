import { screen, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { resetCases } from '@/api/fixtures/cases/handlers'
import { server } from '@/mocks/server'
import { openAs } from './testing'

const saved: { name: string; blob: Blob }[] = []

beforeEach(() => {
  resetCases()
  saved.length = 0
  let last: Blob
  vi.spyOn(URL, 'createObjectURL').mockImplementation((blob) => {
    last = blob as Blob
    return 'blob:export'
  })
  vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
    saved.push({ name: this.download, blob: last })
  })
})
afterEach(() => vi.restoreAllMocks())

test('a lead downloads the tickets that match the filters', async () => {
  let asked = ''
  server.use(
    http.get('*/api/v1/exports/tickets.ndjson', ({ request }) => {
      asked = new URL(request.url).search
      return new HttpResponse('{"id":"tkt_1"}\n', { headers: { 'Content-Type': 'application/x-ndjson' } })
    }),
  )
  const user = openAs('usr_vikram', '/ops/triage')
  await user.click(await screen.findByRole('link', { name: 'Exports' }))
  await user.selectOptions(await screen.findByLabelText('Status'), 'closed')
  await user.selectOptions(screen.getByLabelText('Region'), 'india')
  await user.click(screen.getByRole('radio', { name: /NDJSON/ }))
  await user.click(screen.getByRole('button', { name: 'Download tickets' }))
  await waitFor(() => expect(saved).toHaveLength(1))
  expect(asked).toBe('?status=closed&region=india')
  expect(saved[0]!.name).toMatch(/^opsdesk-tickets-\d{4}-\d\d-\d\d\.ndjson$/)
  expect(await saved[0]!.blob.text()).toBe('{"id":"tkt_1"}\n')
  expect(await screen.findByText(/Downloaded/)).toBeInTheDocument()
})

test('an agent is told the file holds only their own tickets', async () => {
  openAs('usr_anita', '/ops/exports')
  expect(await screen.findByText(/only the tickets assigned to you/)).toBeInTheDocument()
})

test('a failed download says so and saves nothing', async () => {
  server.use(http.get('*/api/v1/exports/tickets.csv', () => HttpResponse.error()))
  const user = openAs('usr_vikram', '/ops/exports')
  await user.click(await screen.findByRole('button', { name: 'Download tickets' }))
  expect(await screen.findByRole('alert')).toBeInTheDocument()
  expect(saved).toHaveLength(0)
})
