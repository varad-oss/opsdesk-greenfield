import { Select } from '@/design'
import type { Ticket } from './api'
import type { Draft } from './drafts'

const about = (ticket: Ticket) => (ticket.booking_ref ? `booking ${ticket.booking_ref}` : `ticket ${ticket.ticket_number}`)

/** Starting points only: nothing here promises an outcome, and the agent edits the text before sending. */
const REPLIES: { title: string; text: (ticket: Ticket) => string }[] = [
  {
    title: 'We are looking into it',
    text: (ticket) => `Thank you for your message about ${about(ticket)}. We are looking into it and will write here again.`,
  },
  {
    title: 'We need more details',
    text: (ticket) =>
      `To continue with ${about(ticket)}, please send us the guest's name as on the booking, and what you would like us to do.`,
  },
  {
    title: 'We have asked the hotel',
    text: (ticket) => `We have asked the hotel about ${about(ticket)}. We will write here as soon as it answers.`,
  },
  {
    title: 'Is this solved?',
    text: (ticket) => `We believe ${about(ticket)} is taken care of. If anything is still missing, please reply here.`,
  },
]

export function SavedReplies({ ticket, draft }: { ticket: Ticket; draft: Draft }) {
  return (
    <Select
      aria-label="Insert a saved reply"
      className="w-auto"
      value=""
      disabled={draft.isSending}
      onChange={(event) => {
        const reply = REPLIES.find(({ title }) => title === event.target.value)
        if (reply) draft.edit([draft.body.trim(), reply.text(ticket)].filter(Boolean).join('\n\n'))
      }}
    >
      <option value="">Insert a saved reply</option>
      {REPLIES.map(({ title }) => (
        <option key={title}>{title}</option>
      ))}
    </Select>
  )
}
