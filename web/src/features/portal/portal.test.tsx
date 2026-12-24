import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { beforeEach, expect, test } from 'vitest'
import { resetCases } from '@/api/fixtures/cases/handlers'
import { ticket } from '@/api/fixtures/cases/tickets'
import { DEMO_USERS, toPrincipal } from '@/api/fixtures/iam/demo-users'
import { setSession } from '@/api/session'
import { Providers } from '@/app/Providers'
import { buildRoutes } from '@/app/router'
import { routes as assistRoutes } from '@/features/assist'
import { routes as opsRoutes } from '@/features/ops'
import { routes as travelRoutes } from '@/features/travel'
import { server } from '@/mocks/server'
import { routes } from '.'

const PRIYA = 'usr_priya_mns'
const DAY = 86_400_000

function openAs(userId: string, path: string) {
  const principal = toPrincipal(DEMO_USERS.find((user) => user.id === userId)!)
  setSession({ access_token: `mock.${userId}`, expires_at: new Date(Date.now() + 3_600_000).toISOString(), principal })
  const all = [...routes, ...opsRoutes, ...assistRoutes, ...travelRoutes]
  render(
    <Providers>
      <RouterProvider router={createMemoryRouter(buildRoutes(all), { initialEntries: [path] })} />
    </Providers>,
  )
  return userEvent.setup()
}

const overdueRefund = {
  id: 'rfd_77120',
  refund_ref: 'RF-77120',
  booking_ref: 'TBOH-415907',
  amount: { amount_minor: 4_275_000, currency: 'INR' },
  destination: 'agency_wallet',
  status: 'pending_supplier',
  expected_by: new Date(Date.now() - 2 * DAY).toISOString(),
  history: [
    { at: new Date(Date.now() - 9 * DAY).toISOString(), status: 'initiated', note: 'Refund started after cancellation' },
    { at: new Date(Date.now() - 7 * DAY).toISOString(), status: 'pending_supplier', note: 'Waiting for the hotel to release funds' },
  ],
  source: { kind: 'booking_system', ref: 'RF-77120', label: 'Refund RF-77120', as_of: new Date().toISOString() },
}

const dubaiClosure = {
  id: 'adv_dxb',
  region: 'middle_east',
  airports: ['DXB'],
  severity: 'critical',
  title: 'Dubai airspace closure',
  summary: 'Flights to and from Dubai are suspended.',
  valid_from: new Date(Date.now() - DAY).toISOString(),
  valid_to: new Date(Date.now() + 2 * DAY).toISOString(),
  issuer: 'Civil aviation authority',
  source: { kind: 'advisory_feed', ref: 'adv_dxb', label: 'Advisory feed', as_of: new Date().toISOString() },
}

beforeEach(() => {
  resetCases([
    ticket(1, { agency_id: 'agy_mns', requester_id: PRIYA, title: 'Late checkout', status: 'open' }),
    ticket(2, { agency_id: 'agy_mns', requester_id: PRIYA, title: 'Invoice copy', status: 'pending' }),
    ticket(3, { agency_id: 'agy_mns', requester_id: PRIYA, title: 'Old one', status: 'resolved' }),
  ])
  server.use(
    http.get('*/api/v1/travel/refunds', () => HttpResponse.json([overdueRefund])),
    http.get('*/api/v1/travel/advisories', () => HttpResponse.json([dubaiClosure])),
    http.get('*/api/v1/assist/sessions/:id', () =>
      HttpResponse.json({
        session: { id: 'ses_wait' },
        messages: [{ id: 'm1', role: 'user', content: 'Cancel the Rao stay if the hotel waives the fee' }],
      }),
    ),
    http.get('*/api/v1/assist/sessions', () =>
      HttpResponse.json({
        items: [
          { id: 'ses_wait', agency_id: 'agy_mns', user_id: PRIYA, status: 'waiting_user', created_at: new Date().toISOString() },
          { id: 'ses_done', agency_id: 'agy_mns', user_id: PRIYA, status: 'closed', created_at: new Date().toISOString() },
        ],
        next_cursor: null,
      }),
    ),
  )
})

test('an agency lands on Home and its menu covers refunds and travel alerts', async () => {
  openAs(PRIYA, '/agency')
  expect(await screen.findByRole('heading', { level: 1, name: 'Home' })).toBeInTheDocument()
  const menu = screen.getByRole('navigation', { name: /main|primary|sections/i })
  for (const name of ['Home', 'Assistant', 'Tickets', 'Bookings', 'Refunds', 'Travel alerts']) {
    expect(within(menu).getByRole('link', { name })).toBeInTheDocument()
  }
})

test('Home says what needs the agency: a decision, an overdue refund and an alert on a booking', async () => {
  openAs(PRIYA, '/agency/home')
  const needs = await screen.findByRole('region', { name: 'Needs you' })
  expect(await within(needs).findByRole('link', { name: /answer the assistant conversation/i })).toHaveAttribute(
    'href',
    '/agency/assist/ses_wait',
  )
  expect(await within(needs).findByText(/Cancel the Rao stay if the hotel waives the fee/)).toBeInTheDocument()
  expect(await within(needs).findByText(/RF-77120/)).toBeInTheDocument()
  expect(within(needs).getByText(/overdue/i)).toBeInTheDocument()
  expect(await within(needs).findByText(/Dubai airspace closure/)).toBeInTheDocument()
  expect(within(needs).getByText(/TBOH-418230/)).toBeInTheDocument()

  const tickets = screen.getByRole('region', { name: 'Your tickets' })
  expect(await within(tickets).findByText('2')).toBeInTheDocument() // open and pending, not the resolved one
})

test('Home shows the three newest waiting conversations and counts the older ones', async () => {
  const at = (hoursAgo: number) => new Date(Date.now() - hoursAgo * 3_600_000).toISOString()
  server.use(
    http.get('*/api/v1/assist/sessions', () =>
      HttpResponse.json({
        items: [5, 1, 4, 2, 3].map((hoursAgo) => ({
          id: `ses_${hoursAgo}`,
          agency_id: 'agy_mns',
          user_id: PRIYA,
          status: 'waiting_user',
          created_at: at(hoursAgo),
        })),
        next_cursor: null,
      }),
    ),
  )
  openAs(PRIYA, '/agency/home')
  const needs = await screen.findByRole('region', { name: 'Needs you' })
  await within(needs).findAllByRole('link', { name: /answer the assistant conversation/i })
  const links = within(needs).getAllByRole('link', { name: /answer the assistant conversation/i })
  expect(links.map((link) => link.getAttribute('href'))).toEqual([
    '/agency/assist/ses_1',
    '/agency/assist/ses_2',
    '/agency/assist/ses_3',
  ])
  expect(within(needs).getByText(/2 older assistant conversations also wait/)).toBeInTheDocument()
  expect(within(needs).getByRole('link', { name: 'See all conversations' })).toHaveAttribute('href', '/agency/assist')
})

test('Home with nothing pending says so plainly', async () => {
  resetCases([])
  server.use(
    http.get('*/api/v1/travel/refunds', () => HttpResponse.json([])),
    http.get('*/api/v1/travel/advisories', () => HttpResponse.json([])),
    http.get('*/api/v1/assist/sessions', () => HttpResponse.json({ items: [], next_cursor: null })),
  )
  openAs(PRIYA, '/agency/home')
  expect(await screen.findByText('Nothing needs you right now.')).toBeInTheDocument()
})

test('Refunds lists each refund with amount, status, due date and its history', async () => {
  const user = openAs(PRIYA, '/agency/refunds')
  const row = (await screen.findByText('RF-77120')).closest('li')!
  expect(within(row).getByText(/₹42,750/)).toBeInTheDocument()
  expect(within(row).getByText('Waiting on supplier')).toBeInTheDocument()
  expect(within(row).getByText(/overdue/i)).toBeInTheDocument()
  expect(within(row).getByRole('link', { name: 'TBOH-415907' })).toHaveAttribute('href', '/agency/bookings/TBOH-415907')
  await user.click(within(row).getByRole('button', { name: /history/i }))
  expect(within(row).getByText('Waiting for the hotel to release funds')).toBeInTheDocument()
})

test('Travel alerts name the bookings each alert touches and offer the assistant', async () => {
  openAs(PRIYA, '/agency/alerts')
  const alert = (await screen.findByRole('heading', { name: 'Dubai airspace closure' })).closest('article')!
  expect(within(alert).getByText('Critical')).toBeInTheDocument()
  expect(await within(alert).findByRole('link', { name: /TBOH-418230/ })).toHaveAttribute(
    'href',
    '/agency/bookings/TBOH-418230',
  )
  expect(within(alert).getByRole('link', { name: 'Ask the assistant' })).toHaveAttribute('href', '/agency/assist')
})

test('a supplier lands on an overview of what waits on them, with answered threads kept apart', async () => {
  const user = openAs('usr_sup_azure', '/supplier')
  expect(await screen.findByRole('heading', { level: 1, name: 'Overview' })).toBeInTheDocument()
  const waiting = await screen.findByRole('region', { name: 'Waiting for your reply' })
  expect(await within(waiting).findByRole('link', { name: /Dubai overbooking/ })).toHaveAttribute(
    'href',
    '/supplier/threads/sdc_10996',
  )
  const menu = screen.getByRole('navigation', { name: /main|primary|sections/i })
  for (const name of ['Overview', 'Inbox', 'Answered']) {
    expect(within(menu).getByRole('link', { name })).toBeInTheDocument()
  }
  await user.click(within(menu).getByRole('link', { name: 'Answered' }))
  expect(await screen.findByText('Nothing answered yet')).toBeInTheDocument()
})

test('Answered lists the threads a supplier has already replied to', async () => {
  openAs('usr_sup_lotus', '/supplier/answered')
  expect(await screen.findByRole('link', { name: /Refund release · RF-77120/ })).toHaveAttribute(
    'href',
    '/supplier/threads/sdc_10988',
  )
})

const day = (offset: number) => new Intl.DateTimeFormat('en-CA').format(Date.now() + offset * DAY)
const stay = (ref: string, checkIn: number, nights: number, guests: string[], status = 'confirmed') => ({
  booking_ref: ref,
  item_id: `bki_${ref}`,
  status,
  hotel: 'Azure Creek Hotel',
  city: 'Dubai',
  room_type: 'Deluxe',
  board: 'Breakfast included',
  check_in: day(checkIn),
  check_out: day(checkIn + nights),
  nights,
  lead_guest: guests[0],
  guests,
})

test('a hotel sees who is staying now, who arrives next and past stays, with no prices', async () => {
  server.use(
    http.get('*/api/v1/supplier-portal/stays', () =>
      HttpResponse.json([
        stay('TBOH-100001', -10, 2, ['Old Guest']),
        stay('TBOH-418230', -1, 3, ['Anil Rao', 'Meera Rao']),
        stay('TBOH-430115', 3, 2, ['Zara Noor']),
        stay('TBOH-200002', 5, 1, ['Gone Guest'], 'cancelled'),
      ]),
    ),
  )
  openAs('usr_sup_azure', '/supplier/stays')
  const now = await screen.findByRole('region', { name: 'Staying now' })
  expect(within(now).getByText('Anil Rao, Meera Rao')).toBeInTheDocument()
  expect(within(now).getByText(/Deluxe · Breakfast included/)).toBeInTheDocument()
  const next = screen.getByRole('region', { name: 'Arriving' })
  expect(within(next).getByText('Zara Noor')).toBeInTheDocument()
  expect(within(next).queryByText('Gone Guest')).not.toBeInTheDocument()
  const past = screen.getByRole('region', { name: 'Past and cancelled' })
  expect(within(past).getByText('Old Guest')).toBeInTheDocument()
  expect(within(past).getByText('Gone Guest')).toBeInTheDocument()
  expect(within(past).getByText('Cancelled')).toBeInTheDocument()
  expect(screen.queryByText(/₹/)).not.toBeInTheDocument()
})

test('the hotel overview lists arrivals in the next seven days', async () => {
  server.use(
    http.get('*/api/v1/supplier-portal/stays', () =>
      HttpResponse.json([stay('TBOH-430115', 3, 2, ['Zara Noor']), stay('TBOH-300003', 20, 2, ['Later Guest'])]),
    ),
  )
  openAs('usr_sup_azure', '/supplier/overview')
  const arrivals = await screen.findByRole('region', { name: 'Arriving in the next 7 days' })
  expect(await within(arrivals).findByText('Zara Noor')).toBeInTheDocument()
  expect(within(arrivals).queryByText('Later Guest')).not.toBeInTheDocument()
  const menu = screen.getByRole('navigation', { name: 'Main' })
  expect(within(menu).getByRole('link', { name: 'Stays' })).toHaveAttribute('href', '/supplier/stays')
})

test('Home surfaces an error alert when refunds fail to load', async () => {
  server.use(
    http.get('*/api/v1/travel/refunds', () => HttpResponse.json({ detail: 'Refunds unavailable' }, { status: 400 })),
  )
  openAs(PRIYA, '/agency/home')
  expect(await screen.findAllByRole('alert')).not.toHaveLength(0)
  expect(screen.queryByText(/Nothing waits on you/)).not.toBeInTheDocument()
})

test('Travel alerts surfaces an error alert when bookings fail to load', async () => {
  server.use(
    http.get('*/api/v1/travel/bookings', () => HttpResponse.json({ detail: 'Bookings unavailable' }, { status: 400 })),
  )
  openAs(PRIYA, '/agency/alerts')
  expect(await screen.findAllByRole('alert')).not.toHaveLength(0)
})

test('Supplier overview surfaces an error alert when stays fail to load', async () => {
  server.use(
    http.get('*/api/v1/supplier-portal/stays', () => HttpResponse.json({ detail: 'Stays unavailable' }, { status: 400 })),
  )
  openAs('usr_sup_azure', '/supplier/overview')
  expect(await screen.findAllByRole('alert')).not.toHaveLength(0)
})
