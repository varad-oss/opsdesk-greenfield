import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { expect, test } from 'vitest'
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
