import { screen, waitFor, within } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { beforeEach, expect, test } from 'vitest'
import { resetCases } from '@/api/fixtures/cases/handlers'
import { resetInsights } from '@/api/fixtures/insights/handlers'
import { server } from '@/mocks/server'
import { openAs } from './testing'

beforeEach(() => {
  resetCases()
  resetInsights()
})

test('a lead sees the top theme first and opens one of its tickets', async () => {
  const user = openAs('usr_vikram', '/ops/triage')
  await user.click(await screen.findByRole('link', { name: 'Insights' }))
  const themes = await screen.findByRole('list', { name: 'Themes this week' })
  const [first, second] = within(themes).getAllByRole('button')
  expect(first).toHaveTextContent(/refund delay/i)
  expect(first).toHaveTextContent('2 tickets')
  expect(first).toHaveTextContent('Up on last week')
  expect(first).toHaveAttribute('aria-pressed', 'true')
  expect(await screen.findByRole('link', { name: /delayed Phuket refund/ })).toBeInTheDocument()

  await user.click(second!)
  expect(await screen.findByRole('heading', { level: 2, name: /overbooking/i })).toBeInTheDocument()
  await user.click(await screen.findByRole('link', { name: /overbooked for tonight/ }))
  expect(await screen.findByRole('heading', { level: 1, name: /overbooked for tonight/ })).toBeInTheDocument()
})

test('a lead links a theme to product work', async () => {
  const user = openAs('usr_vikram', '/ops/insights')
  await user.click(await screen.findByRole('button', { name: 'Link product work' }))
  await user.type(screen.getByLabelText('Issue key or web address'), 'PAY-12')
  await user.click(screen.getByRole('button', { name: 'Save link' }))
  expect(await screen.findByText('Jira: PAY-12')).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Change link' }))
  await user.clear(screen.getByLabelText('Issue key or web address'))
  await user.type(screen.getByLabelText('Issue key or web address'), 'https://example.test/PAY-12')
  await user.click(screen.getByRole('button', { name: 'Save link' }))
  expect(await screen.findByRole('link', { name: 'https://example.test/PAY-12' })).toHaveAttribute('rel', 'noreferrer')
})

test('an escalation manager reads insights but cannot change them', async () => {
  openAs('usr_esha', '/ops/insights')
  expect(await screen.findByRole('list', { name: 'Themes this week' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Link product work' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Update themes' })).not.toBeInTheDocument()
})

test('Insights is not offered to a desk agent', async () => {
  openAs('usr_anita', '/ops/triage')
  expect(await screen.findByRole('link', { name: 'At risk' })).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Insights' })).not.toBeInTheDocument()
})

test('updating the themes reads them again once the job is done', async () => {
  let reads = 0
  let announce = () => {}
  const done = new Promise<void>((resolve) => (announce = resolve))
  server.use(
    http.get('*/api/v1/insights/themes', () => {
      reads += 1
      return HttpResponse.json([])
    }),
    http.post('*/api/v1/insights/recompute', () => {
      announce()
      return HttpResponse.json({ job_id: 'job_1' })
    }),
    http.get('*/api/v1/events/stream', async () => {
      await done
      const type = 'insights.themes.recomputed'
      const event = { id: 'evt_1', type, subject: 'themes', data: { theme_ids: [] } }
      return new HttpResponse(`id: evt_1\nevent: ${type}\ndata: ${JSON.stringify(event)}\n\n`, {
        headers: { 'Content-Type': 'text/event-stream' },
      })
    }),
  )
  const user = openAs('usr_vikram', '/ops/insights')
  expect(await screen.findByText('No themes this week')).toBeInTheDocument()
  expect(reads).toBe(1)
  await user.click(screen.getByRole('button', { name: 'Update themes' }))
  await waitFor(() => expect(reads).toBeGreaterThan(1), { timeout: 2000 })
  await waitFor(() => expect(screen.getByRole('button', { name: 'Update themes' })).toBeEnabled())
})
