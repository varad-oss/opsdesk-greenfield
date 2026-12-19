// Synthetic tickets for mock mode and tests. They follow contract sections 16.2 and 16.3.
import type { components } from '@/api/generated/cases'

type Schemas = components['schemas']
export type Ticket = Schemas['Ticket']
export type TicketMessage = Schemas['TicketMessage']
export type TimelineEvent = Schemas['TimelineEvent']

export const minutesFromNow = (minutes: number) => new Date(Date.now() + minutes * 60_000).toISOString()

/** Every instant is relative to now, so a screen never shows a stale demo. */
export function ticket(number: number, fields: Partial<Ticket> & Pick<Ticket, 'title' | 'agency_id' | 'requester_id'>): Ticket {
  const { id = `tkt_${number}`, created_at = minutesFromNow(-60), region = null, ...rest } = fields
  return {
    id,
    ticket_number: `OD-${number}`,
    description: fields.title,
    priority: 'p3',
    status: 'open',
    queue: region ? `desk:${region}` : 'triage',
    region,
    created_via: 'portal',
    created_by: { type: 'user', id: fields.requester_id, display_name: 'Agency user' },
    created_at,
    updated_at: created_at,
    linked_count: 0,
    tags: [],
    theme_ids: [],
    sla: { policy_code: 'p3', due_reason: 'priority', state: 'ok', minutes_remaining: 600 },
    ...rest,
  }
}

export const demoTickets = (): Ticket[] => [
  ticket(11015, {
    title: 'Check the delayed Phuket refund for the Kapoor family',
    description: 'The assistant could not finish this request. Refund RF-77120 is 9 days old.',
    agency_id: 'agy_mns',
    requester_id: 'usr_priya_mns',
    intent_code: 'refund_status',
    intent_source: 'agent',
    status: 'new',
    region: 'southeast_asia',
    booking_ref: 'TBOH-415907',
    created_via: 'assistant',
    created_by: { type: 'ai_agent', id: null, display_name: 'OpsDesk Assistant', on_behalf_of: 'usr_priya_mns' },
    created_at: minutesFromNow(-4),
    linked_count: 2,
  }),
  ticket(11007, {
    title: 'Airspace closure: guests cannot reach Dubai',
    description: 'Their flight cannot land today.',
    agency_id: 'agy_flc',
    requester_id: 'usr_layla_flc',
    intent_code: 'disruption_advisory',
    priority: 'p1',
    region: 'middle_east',
    booking_ref: 'TBOH-418230',
    hotel_timezone: 'Asia/Dubai',
    lcd_at: '2026-12-18T10:00:00Z',
    lcd_local: '2026-12-18T14:00:00+04:00',
    created_at: minutesFromNow(-95),
    sla: {
      policy_code: 'p1',
      due_reason: 'priority',
      state: 'at_risk',
      minutes_remaining: 25,
      first_response_due_at: minutesFromNow(-80),
      resolution_due_at: minutesFromNow(25),
    },
  }),
  ticket(10996, {
    title: 'Dubai hotel is overbooked for tonight',
    description: 'The hotel says it has no room for our guest.',
    agency_id: 'agy_flc',
    requester_id: 'usr_layla_flc',
    intent_code: 'overbooking_relocation',
    priority: 'p2',
    region: 'middle_east',
    assignee_id: 'usr_anita',
    created_at: minutesFromNow(-180),
    sla: { policy_code: 'p2', due_reason: 'priority', state: 'breached', minutes_remaining: -20 },
  }),
  ticket(10988, {
    title: 'Kapoor refund has not arrived',
    description: 'The Phuket booking is cancelled but no refund came.',
    agency_id: 'agy_mns',
    requester_id: 'usr_priya_mns',
    intent_code: 'refund_status',
    status: 'pending',
    region: 'southeast_asia',
    booking_ref: 'TBOH-415907',
    assignee_id: 'usr_mei',
    created_at: minutesFromNow(-4 * 24 * 60),
    linked_count: 2,
  }),
  ticket(10941, {
    title: 'Cancel Lotus Bay for the Kapoor family',
    description: 'Please cancel the Phuket stay.',
    agency_id: 'agy_mns',
    requester_id: 'usr_priya_mns',
    intent_code: 'cancellation',
    status: 'resolved',
    region: 'southeast_asia',
    booking_ref: 'TBOH-415907',
    assignee_id: 'usr_mei',
    created_at: minutesFromNow(-8 * 24 * 60),
    linked_count: 2,
    sla: { policy_code: 'p3', due_reason: 'priority', state: 'met' },
  }),
]
