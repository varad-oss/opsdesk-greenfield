// Every code the API sends (statuses, kinds, stages, policy keys) is shown through here.
// Screens never print a raw enum: unknown keys fall back to sentence case and warn in development.

const WORDS: Record<string, string> = {
  // tickets
  new: 'New',
  open: 'Open',
  pending: 'Pending',
  escalated: 'Escalated',
  resolved: 'Resolved',
  closed: 'Closed',
  // SLA
  at_risk: 'At risk',
  breached: 'Past due',
  met: 'Met',
  paused: 'Paused',
  // assistant sessions, issues and runs
  active: 'In progress',
  investigating: 'Investigating',
  running: 'Working',
  waiting_user: 'Waiting for you',
  awaiting_user: 'Waiting for you',
  waiting_external: 'Waiting on others',
  awaiting_external: 'Waiting on others',
  handed_off: 'Handed off to operations',
  completed: 'Completed',
  failed: 'Failed',
  // operations
  proposed: 'Proposed',
  quoted: 'Quoted',
  awaiting_consent: 'Waiting for consent',
  consented: 'Consented',
  awaiting_approval: 'Waiting for approval',
  approved: 'Approved',
  executing: 'In progress',
  submitted: 'Sent to supplier',
  confirmed: 'Confirmed',
  verified: 'Verified',
  compensating: 'Reversing',
  compensated: 'Reversed',
  expired: 'Expired',
  withdrawn: 'Withdrawn',
  superseded: 'Replaced by a newer quote',
  declined: 'Declined',
  rejected: 'Rejected',
  draft: 'Draft',
  done: 'Done',
  // details the assistant may still need
  booking_ref: 'Booking reference',
  target_room_type: 'Room type',
  corrected_name: 'Corrected name',
  // regions
  india: 'India',
  middle_east: 'Middle East',
  southeast_asia: 'Southeast Asia',
  europe: 'Europe',
  global: 'Global',
  // refunds and bookings
  initiated: 'Started',
  pending_supplier: 'Waiting on supplier',
  processing: 'Processing',
  cancelled: 'Cancelled',
  partially_cancelled: 'Partly cancelled',
  unconfirmed: 'Not confirmed',
  // supplier conversations and waivers
  awaiting_reply: 'Waiting for reply',
  answered: 'Answered',
  requested: 'Requested',
  info_requested: 'More information asked for',
  need_info: 'Needs information',
  alternative_offered: 'Alternative offered',
  accepted: 'Accepted',
  returned: 'Returned',
  // request types and option kinds
  cancellation: 'Cancellation',
  refund_status: 'Refund status',
  reconfirmation: 'Reconfirmation',
  name_correction: 'Name correction',
  overbooking: 'Overbooking',
  travel_advisory: 'Travel advisory',
  payment_issue: 'Payment issue',
  supplier_complaint: 'Supplier complaint',
  special_assistance: 'Special assistance',
  cancel: 'Cancel',
  amend_dates: 'Change dates',
  amend_name: 'Correct name',
  amend_room: 'Change room',
  date_change: 'Change dates',
  alternative_hotel: 'Alternative hotel',
  waiver_then_cancel: 'Waiver, then cancel',
  credit: 'Credit',
  refund_chase: 'Chase refund',
  reconfirm: 'Reconfirm',
  escalate: 'Escalate',
  no_action: 'No action',
  waiver_request: 'Waiver request',
  availability: 'Availability',
  info: 'Information',
  // disruptions
  flight_cancellations: 'Flight cancellations',
  airspace_closure: 'Airspace closure',
  weather: 'Weather',
  strike: 'Strike',
  // documents
  uploaded: 'Uploaded',
  analyzing: 'Reading',
  analyzed: 'Read',
  // presence
  online: 'Online',
  away: 'Away',
  offline: 'Offline',
}

/** Policy and rule keys, as the knowledge base names them. */
const POLICY: Record<string, string> = {
  'refund.sla.days': 'Refund time limit',
  'waiver.force_majeure.airspace': 'Force-majeure waiver (airspace closure)',
  'retention.date_change.same_rate': 'Date change at the same rate',
  'supplier.silence.escalation_hours': 'Supplier silence before escalation',
}

const warned = new Set<string>()

function sentence(key: string): string {
  const words = key.replace(/[._-]+/g, ' ').trim()
  return words.charAt(0).toUpperCase() + words.slice(1)
}

/** A person-readable label for any code the API sends. */
export function labelFor(key: string | null | undefined): string {
  if (!key) return ''
  const known = WORDS[key] ?? POLICY[key]
  if (known) return known
  if (import.meta.env.DEV && !warned.has(key)) {
    warned.add(key)
    console.warn(`labelFor: no label for "${key}"`)
  }
  return sentence(key)
}

/** Policy keys, including versioned ones such as `refund.sla.days (kb_v1)`. */
export function policyLabel(key: string): string {
  const bare = key.replace(/\s*\(.*\)\s*$/, '')
  return POLICY[bare] ?? sentence(bare.split('.').slice(-2).join(' '))
}

/** Replaces raw codes inside a sentence written by a system (a finding or a note). */
export function humanizeText(text: string): string {
  return text
    .replace(/\b([a-z]+(?:\.[a-z_]+){1,3})\b(?:\s*\(kb_v\d+\))?/g, (match, key: string) =>
      POLICY[key] ? POLICY[key] : match,
    )
    .replace(/\b([a-z]+_[a-z_]+)\b/g, (match, key: string) => WORDS[key]?.toLowerCase() ?? match)
    .replace(/\b(\d{4})-(\d{2})-(\d{2})\b/g, (match, year: string, month: string, day: string) => {
      const at = new Date(Date.UTC(+year, +month - 1, +day))
      return Number.isNaN(at.getTime()) ? match : `${+day} ${MONTHS[at.getUTCMonth()]} ${year}`
    })
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
