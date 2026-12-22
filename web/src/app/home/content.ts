import {
  BadgeCheck,
  Bell,
  Bot,
  Building2,
  ChartColumn,
  Download,
  FileText,
  FlaskConical,
  Headset,
  Hotel,
  Link2,
  ListChecks,
  type LucideIcon,
  MessagesSquare,
  Route,
  Sparkles,
  Timer,
  TriangleAlert,
  Users,
} from 'lucide-react'

// Every line here describes something the code does today. Check the code before adding a claim.

export const SECTIONS = [
  { id: 'product', label: 'Product' },
  { id: 'capabilities', label: 'Capabilities' },
  { id: 'how-it-works', label: 'How it works' },
  { id: 'security', label: 'Security' },
] as const

export const PORTALS = [
  {
    icon: Building2,
    name: 'Agency portal',
    who: 'Travel agencies',
    text: 'Raise a ticket against a booking or describe the problem to the assistant, follow progress, and approve or decline quotes.',
  },
  {
    icon: Headset,
    name: 'Operations console',
    who: 'TBO operations staff',
    text: 'Triage and queues ordered by deadline, the ticket workspace, escalations, approvals, disruptions, insights and exports.',
  },
  {
    icon: Hotel,
    name: 'Supplier portal',
    who: 'Hotels',
    text: 'Answer the conversations they are part of. A hotel sees nothing else, and agencies never see those conversations.',
  },
] as const

export type Shot = { src: string; width: number; height: number; alt: string; caption: string }

export const HERO_SHOT: Shot = {
  src: '/home/ticket-workspace.webp',
  width: 1920,
  height: 1200,
  alt: 'The OpsDesk ticket workspace for an airspace-closure ticket: priority P1 and at risk of missing its due time, the conversation and reply box, due times in the details panel, and six earlier linked tickets of the same type.',
  caption: 'Ticket workspace, signed in as an operations lead. Synthetic demo data.',
}

export const SHOWCASE: { title: string; text: string; shot: Shot }[] = [
  {
    title: 'The assistant shows its working',
    text: 'An agency describes the problem in its own words. The assistant splits it into separate issues, checks booking records, supplier terms, refund rules, flight status and advisories, and lists every finding with its source.',
    shot: {
      src: '/home/assistant-investigation.webp',
      width: 1920,
      height: 1200,
      alt: 'An assistant conversation about three bookings. The reply gives a cancellation charge, a pending refund and a confirmation number. Beside it, the agent stage, 47 completed checks, and the first issue with evidence from cancellation terms, flight status and an airspace advisory.',
      caption: 'Assistant investigation in the agency portal. Synthetic demo data.',
    },
  },
  {
    title: 'Nothing changes without consent',
    text: 'A cancellation or date change starts as a quote: charge, refund, fees, policy tier and an expiry time. The agency approves that exact quote. If the price, terms or booking change before it runs, OpsDesk asks for a new one.',
    shot: {
      src: '/home/consent-card.webp',
      width: 1267,
      height: 846,
      alt: 'A consent card for cancelling booking TBOH-418230 under the one-night tier: charge ₹18,400, refund ₹36,800, fees ₹0, an expiry time, a short quote hash, conditions, and Approve and Decline buttons.',
      caption: 'Consent card for one quote. Synthetic demo data.',
    },
  },
  {
    title: 'Work the queue by deadline',
    text: 'Each ticket has a first-reply and a resolution due time, set by its priority or by the booking’s free-cancellation deadline. At risk lists the tickets that are late or close to it, whoever has them.',
    shot: {
      src: '/home/at-risk-queue.webp',
      width: 1920,
      height: 667,
      alt: 'The At risk queue: five tickets ordered by time left, two already past due and three close to it, with priority, status, request type, agency, free-cancellation deadline and assignee.',
      caption: 'At risk queue. Synthetic demo data.',
    },
  },
  {
    title: 'Hotels reply in their own portal',
    text: 'Staff open a conversation with a hotel from the ticket. The hotel answers in the supplier portal, sees only that conversation, and keeps it when the ticket moves to someone else.',
    shot: {
      src: '/home/supplier-thread.webp',
      width: 1320,
      height: 672,
      alt: 'A supplier portal conversation titled “Dubai overbooking, room needed tonight”, awaiting the hotel’s reply, with the recipients, a message from operations, and a reply box.',
      caption: 'Supplier portal, signed in as a hotel. Synthetic demo data.',
    },
  },
]

type Capability = { icon: LucideIcon; title: string; text: string }

export const CAPABILITY_GROUPS: { title: string; items: Capability[] }[] = [
  {
    title: 'Run the desk',
    items: [
      { icon: ListChecks, title: 'Triage and queues', text: 'Triage, My queue, At risk, Browse and Escalations views over every open ticket.' },
      {
        icon: Route,
        title: 'Routing with a reason',
        text: 'New tickets are assigned by region, priority, availability, skill and load, and the ticket records why.',
      },
      {
        icon: Timer,
        title: 'Due times',
        text: 'First-reply and resolution targets that pause while waiting for a reply and show when a ticket is at risk or breached.',
      },
      { icon: Link2, title: 'Linked tickets', text: 'Earlier tickets about the same booking or request appear beside the one being worked.' },
      {
        icon: Users,
        title: 'Escalations',
        text: 'Agents escalate a ticket with a reason; an escalation manager accepts it or returns it.',
      },
    ],
  },
  {
    title: 'Resolve with evidence',
    items: [
      {
        icon: Bot,
        title: 'Assistant for agencies',
        text: 'Investigates requests in a conversation. What it cannot finish becomes a ticket with a handoff brief.',
      },
      {
        icon: Sparkles,
        title: 'Copilot for staff',
        text: 'Summarise a ticket, suggest the next action, draft a reply or start an investigation.',
      },
      {
        icon: MessagesSquare,
        title: 'Ticket workspace',
        text: 'Replies, internal notes, saved replies, history, side conversations and the assistant’s trace in one place.',
      },
      {
        icon: FileText,
        title: 'Documents',
        text: 'PDFs and images attached to a ticket are read and compared with the linked booking.',
      },
      {
        icon: TriangleAlert,
        title: 'Disruptions',
        text: 'Travel alerts list the confirmed bookings they affect, and staff can review a bulk plan for them.',
      },
    ],
  },
  {
    title: 'Control and visibility',
    items: [
      {
        icon: BadgeCheck,
        title: 'Approvals',
        text: 'Charges or refunds above a set amount wait for an escalation manager or operations lead.',
      },
      {
        icon: ChartColumn,
        title: 'Insights',
        text: 'This week’s recurring themes across tickets. An operations lead can link a theme to a product issue.',
      },
      {
        icon: Download,
        title: 'Exports',
        text: 'Every ticket as CSV or NDJSON, streamed from the database with no row limit.',
      },
      { icon: Bell, title: 'Live updates', text: 'Open screens update as changes happen, and the people involved are notified.' },
      {
        icon: FlaskConical,
        title: 'Assistant evaluations',
        text: 'Staff can see evaluation results for the assistant and the step-by-step trace of each run.',
      },
    ],
  },
]

export const STEPS = [
  {
    title: 'An agency raises the problem',
    text: 'As a ticket against a booking reference, or by describing it to the assistant.',
  },
  {
    title: 'Triage and routing',
    text: 'The ticket goes to an owner with the reason recorded, and gets first-reply and resolution due times.',
  },
  {
    title: 'Investigation with sources',
    text: 'The assistant checks the booking, supplier terms, policy rules, documents, flight status and advisories. Each finding names its source.',
  },
  {
    title: 'An exact quote',
    text: 'If the fix changes the booking, OpsDesk prices it: charge, refund, fees, policy tier and an expiry time.',
  },
  {
    title: 'Consent and approval',
    text: 'The agency approves that quote. Above a set amount, an escalation manager or operations lead approves it too.',
  },
  {
    title: 'Execution, once',
    text: 'The change is submitted with an execution key, so a retry cannot apply it twice.',
  },
  {
    title: 'Verification and handoff',
    text: 'The booking and refund are read back before anyone is told it is done. Anything left goes to the operations team with a brief of the evidence.',
  },
] as const

export const SAFEGUARDS = [
  {
    title: 'Agencies are kept apart',
    text: 'Every query is filtered by agency, and Postgres row-level security refuses the rest. Another agency’s ticket or booking is simply not found.',
  },
  {
    title: 'Findings carry their sources',
    text: 'Before a reply is sent, every amount, percentage, date and reference in it is checked against data read for that agency.',
  },
  {
    title: 'Consent is bound to one quote',
    text: 'Consent names a quote by its hash. If the price, policy tier or booking changes, the operation stops and a new quote is needed.',
  },
  {
    title: 'Approval before larger amounts move',
    text: 'Above the approval threshold, a manager approves the same quote before anything is submitted.',
  },
  {
    title: 'Idempotent execution',
    text: 'Each operation has one execution key. Repeating a request returns the same result instead of a second change.',
  },
  {
    title: 'Verified, then reported',
    text: 'An operation counts as done only after the provider’s records match what was confirmed.',
  },
  {
    title: 'An audit trail for every step',
    text: 'Each state change of an operation is written to the audit log and the ticket history, with who made it.',
  },
] as const
