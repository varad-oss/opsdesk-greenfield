import { http, HttpResponse } from 'msw'
import type { components } from '@/api/generated/travel'
import { getSession } from '@/api/session'
import { supplierHandlers } from './supply'

const paid = { amount_minor: 5520000, currency: 'INR' } as const
export const booking: components['schemas']['BookingSnapshot'] = {
  id: 'bkg_418230', booking_ref: 'TBOH-418230', agency_id: 'agy_mns', status: 'confirmed',
  lead_traveller: 'Anil Rao', paid, total: paid, created_at: '2026-11-27T06:00:00Z',
  travellers: [
    { id: 'trv_418230_0', full_name: 'Anil Rao', type: 'adult' },
    { id: 'trv_418230_1', full_name: 'Meera Rao', type: 'adult' },
  ],
  items: [{
    id: 'bki_418230_1', type: 'hotel', supplier_id: 'sup_azure_creek', status: 'confirmed',
    price: paid, refundable: true, check_in: '2026-12-20', check_out: '2026-12-23', check_in_at: '2026-12-20T10:00:00Z',
    hotel: { name: 'Azure Creek Hotel', city: 'Dubai', country: 'United Arab Emirates',
      region: 'middle_east', timezone: 'Asia/Dubai', room_type: 'Deluxe', board: 'Breakfast included', nights: 3 },
  }],
  policy: {
    id: 'pol_418230', booking_item_id: 'bki_418230_1', current_tier_index: 1, version: 'v1',
    timezone: 'Asia/Dubai', lcd_local: '2026-12-17T14:00:00+04:00', lcd_at: '2026-12-17T10:00:00Z',
    source: { kind: 'booking_system', ref: 'pol_418230', label: 'Cancellation terms v1', as_of: '2026-12-18T06:00:00Z' },
    tiers: [
      { from_hours_before_check_in: 99999, to_hours_before_check_in: 72, charge_type: 'none', value: 0, label: 'Free cancellation' },
      { from_hours_before_check_in: 72, to_hours_before_check_in: 24, charge_type: 'nights', value: 1, label: '1 night' },
      { from_hours_before_check_in: 24, charge_type: 'percent', value: 100, label: '100%' },
    ],
  },
}

function visible() {
  const principal = getSession()?.principal
  return principal && (principal.agency_id === booking.agency_id ||
    ['ops_agent','ops_lead','escalation_manager','admin'].includes(principal.role))
}

export const handlers = [
  ...supplierHandlers,
  http.get('*/api/v1/transactions/operations', () => HttpResponse.json({ items: [], next_cursor: null })),
  http.get('*/api/v1/transactions/approvals', () => HttpResponse.json({ items: [], next_cursor: null })),
  http.get('*/api/v1/travel/disruptions', () => HttpResponse.json([])),
  http.get('*/api/v1/travel/advisories', () => HttpResponse.json([])),
  http.get('*/api/v1/supply/side-conversations', () => HttpResponse.json([])),
  http.get('*/api/v1/travel/bookings', ({ request }) => {
    const q = new URL(request.url).searchParams.get('q')?.toLowerCase() ?? ''
    const match = 'tboh-418230 anil rao meera rao dubai'.includes(q)
    return HttpResponse.json({ items: visible() && match ? [booking] : [], next_cursor: null })
  }),
  http.get('*/api/v1/travel/bookings/:ref', ({ params }) => {
    if (visible() && params.ref === booking.booking_ref) return HttpResponse.json(booking)
    return HttpResponse.json({ code: 'not_found', detail: 'No such booking.' }, { status: 404 })
  }),
]
