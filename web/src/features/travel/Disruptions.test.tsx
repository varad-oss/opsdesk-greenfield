import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { MemoryRouter, Route, Routes } from 'react-router'
import { expect, test, vi } from 'vitest'
import { setSession } from '@/api/session'
import { server } from '@/mocks/server'
import { BookingAlert, DisruptionBanner } from './Alerts'
import { DisruptionsPage } from './Disruptions'
import type { Disruption } from './useDisruptions'

const alert: Disruption = {
  id: 'dsr_dubai', kind: 'airspace_closure', airports: ['DWC', 'DXB'],
  window_from: '2026-12-17T12:00:00Z', window_to: '2026-12-22T12:00:00Z',
  detected_at: '2026-12-18T06:00:00Z', affected_booking_refs: ['TBOH-418230', 'TBOH-430115'],
  source_refs: [{ kind: 'official_advisory', ref: 'adv_dxb_airspace', label: 'Airspace advisory', as_of: '2026-12-18T06:00:00Z' }],
}
const other: Disruption = { ...alert, id: 'dsr_sin', kind: 'flight_cancellations',
  airports: ['SIN'], source_refs: [], affected_booking_refs: [] }

function login(role: 'ops_agent' | 'agency_user' | 'ops_lead') {
  setSession({ access_token: 'test', expires_at: '2030-01-01T00:00:00Z', principal: {
    role, user_id: 'usr_' + role, display_name: 'Tester', supplier_id: null,
    acting_as: 'human', region: null, agency_id: role === 'agency_user' ? 'agy_mns' : null,
  } })
}

function display(path: string, role: Parameters<typeof login>[0] = 'ops_agent') {
  login(role)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><Routes>
    <Route path="/ops/disruptions" element={<DisruptionsPage />} />
    <Route path="/ticket" element={<BookingAlert bookingRef="TBOH-418230" />} />
    <Route path="/banner" element={<DisruptionBanner />} />
  </Routes></MemoryRouter></QueryClientProvider>)
  return userEvent.setup()
}

test('a matching ticket opens its own alert, source and booking without navigating to an agency page', async () => {
  server.use(
    http.get('*/api/v1/travel/disruptions', () => HttpResponse.json([other, alert])),
    http.get('*/api/v1/travel/advisories', () => HttpResponse.json([{
      source: alert.source_refs[0], title: 'Dubai airspace restriction', issuer: 'Aviation authority',
      summary: 'Flights are suspended.',
    }])),
  )
  const user = display('/ticket')
  const link = await screen.findByRole('link', { name: /DXB/ })
  expect(screen.queryByText(/SIN/)).toBeNull()
  await user.click(link)
  expect(await screen.findByText('Dubai airspace restriction')).toBeVisible()
  expect(screen.getByText('Affected bookings (2)')).toBeVisible()
  expect(screen.queryByText('View bulk plan')).toBeNull()
  await user.type(screen.getByLabelText('Filter affected bookings'), 'tboh-418')
  expect(screen.queryByText('TBOH-430115')).toBeNull()
  await user.click(screen.getByRole('button', { name: 'TBOH-418230' }))
  expect(await screen.findByText('Azure Creek Hotel')).toBeVisible()
  await user.click(screen.getByRole('link', { name: /SIN/ }))
  expect(screen.getByText('No confirmed bookings affected')).toBeVisible()
  expect(screen.queryByText('Azure Creek Hotel')).toBeNull()
})

test('an expired link does not silently open an unrelated disruption', async () => {
  server.use(http.get('*/api/v1/travel/disruptions', () => HttpResponse.json([alert])))
  const plan = vi.fn(() => HttpResponse.json({ items: [] }))
  server.use(http.get('*/api/v1/agent/disruptions/dsr_dubai/plan', plan))
  const user = display('/ops/disruptions?disruption=expired', 'ops_lead')
  expect(await screen.findByText('This disruption is no longer active')).toBeVisible()
  expect(screen.queryByText('TBOH-418230')).toBeNull()
  await user.click(screen.getByRole('link', { name: /DXB/ }))
  expect(plan).not.toHaveBeenCalled()
  await user.click(screen.getByText('View bulk plan'))
  expect(await screen.findByText('No affected bookings in this bulk plan')).toBeVisible()
  expect(plan).toHaveBeenCalledTimes(1)
})

test('hides the banner on session change and skips agency requests', async () => {
  const calls = vi.fn(() => HttpResponse.json([alert]))
  server.use(http.get('*/api/v1/travel/disruptions', calls))
  display('/banner', 'agency_user')
  expect(calls).not.toHaveBeenCalled()
  act(() => login('ops_agent'))
  expect(await screen.findByRole('link', { name: /DXB/ })).toBeVisible()
  act(() => login('agency_user'))
  await waitFor(() => expect(screen.queryByRole('link')).toBeNull())
  expect(calls).toHaveBeenCalledTimes(1)
})

test('clears affected references after refresh when the disruption ends', async () => {
  server.use(http.get('*/api/v1/travel/disruptions', () => HttpResponse.json([alert]), { once: true }))
  const user = display('/ops/disruptions')
  expect(await screen.findByText('TBOH-418230')).toBeVisible()
  await user.click(screen.getByRole('button', { name: 'Refresh' }))
  expect(await screen.findByText('No active disruptions')).toBeVisible()
  expect(screen.queryByText('TBOH-418230')).toBeNull()
})
