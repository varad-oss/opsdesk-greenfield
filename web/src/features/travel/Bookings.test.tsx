import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { MemoryRouter } from 'react-router'
import { expect, test } from 'vitest'
import { booking } from '@/api/fixtures/travel/handlers'
import { server } from '@/mocks/server'
import { setSession } from '@/api/session'
import { BookingContextCard, Bookings } from './Bookings'

function signIn(agency: string) {
  setSession({
    access_token: 'test', expires_at: '2030-01-01T00:00:00Z',
    principal: { role: 'agency_user', agency_id: agency, user_id: agency + '_user', acting_as: 'human',
      display_name: 'Requester', supplier_id: null, region: null },
  })
}

function display(component: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter>{component}</MemoryRouter></QueryClientProvider>)
}

test('shows the hotel deadline, travellers, amount and active tier', async () => {
  signIn('agy_mns')
  display(<BookingContextCard bookingRef="TBOH-418230" />)
  expect(screen.getByRole('heading', { name: 'Booking' })).toBeInTheDocument()
  expect(await screen.findByText('Azure Creek Hotel')).toBeInTheDocument()
  expect(screen.getByText('Anil Rao, Meera Rao')).toBeInTheDocument()
  expect(screen.getByText('1 night').closest('li')).toHaveAttribute('aria-current', 'true')
  expect(screen.getByText(/17 Dec 2026, 14:00/)).toBeInTheDocument()
  expect(screen.getAllByText(/55,200/)).toHaveLength(2)
})

test('counts down to the cancellation deadline while retaining hotel and UTC time', async () => {
  signIn('agy_mns')
  const deadline = new Date(Date.now() + 90 * 60_000)
  server.use(http.get('*/api/v1/travel/bookings/:ref', () => HttpResponse.json({
    ...booking, policy: { ...booking.policy, lcd_at: deadline.toISOString() },
  })))
  display(<BookingContextCard bookingRef="TBOH-418230" />)
  expect(await screen.findByText('1h 30m until the deadline')).toBeVisible()
  const times = screen.getByText(/Free cancellation deadline/)
  expect(times).toHaveTextContent('Asia/Dubai')
  expect(times).toHaveTextContent(deadline.toUTCString())
})

test('a foreign agency cannot see the hotel', async () => {
  signIn('agy_bnr')
  display(<BookingContextCard bookingRef="TBOH-418230" />)
  expect(await screen.findByRole('alert')).toHaveTextContent('No such booking.')
  expect(screen.queryByText('Azure Creek Hotel')).toBeNull()
})

test('search filters the list and links to the detail page', async () => {
  signIn('agy_mns')
  display(<Bookings />)
  expect(await screen.findByRole('link')).toHaveAttribute('href', '/agency/bookings/TBOH-418230')
  const user = userEvent.setup()
  await user.type(screen.getByRole('searchbox'), 'Phuket{Enter}')
  expect(await screen.findByText('No matching bookings')).toBeInTheDocument()
})

test('shows the open change and fetches only the selected type of stay comparison', async () => {
  signIn('agy_mns')
  const kinds: (string | null)[] = []
  server.use(
    http.get('*/api/v1/travel/bookings/TBOH-418230', () => HttpResponse.json({
      ...booking, open_operations: [{ id: 'opn_test', type: 'cancel_booking', state: 'awaiting_consent',
        charge: { amount_minor: 1840000, currency: 'INR' } }],
    })),
    http.get('*/api/v1/travel/bookings/TBOH-418230/alternatives', ({ request }) => {
      const kind = new URL(request.url).searchParams.get('kind')
      kinds.push(kind)
      const hotel = kind === 'alternative_hotel'
      return HttpResponse.json([{ kind, available: true, valid_until: '2026-12-18T06:30:00Z',
        source: { kind: 'booking_system', ref: 'room1', label: 'Inventory', as_of: '2026-12-18T06:00:00Z' },
        description: hotel ? 'Palm Quay Hotel' : 'Move to 21 Dec',
        price_difference: { amount_minor: hotel ? -360000 : 0, currency: 'INR' },
      }])
    }),
  )
  display(<BookingContextCard bookingRef="TBOH-418230" />)
  expect(await screen.findByText('Waiting for consent')).toBeVisible()
  expect(screen.getByText(/18,400/)).toBeVisible()
  expect(kinds).toEqual([])
  const user = userEvent.setup()
  await user.click(screen.getByRole('button', { name: 'Compare hotels' }))
  expect(await screen.findByText('Palm Quay Hotel')).toBeVisible()
  expect(screen.getByText(/3,600/)).toBeVisible()
  await user.click(screen.getByRole('button', { name: 'Check next night' }))
  expect(await screen.findByText('Same price')).toBeVisible()
  expect(screen.queryByText('Palm Quay Hotel')).toBeNull()
  expect(kinds).toEqual(['alternative_hotel', 'date_change'])
})
