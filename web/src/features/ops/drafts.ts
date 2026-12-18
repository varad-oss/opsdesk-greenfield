import { useState } from 'react'
import { type MessageKind, useSendMessage } from './api'

/** One unsent message. Editing makes it a new message; sending the same text again is a retry of the old one. */
export function useDraft(ticketId: string, kind: MessageKind) {
  const [draft, setDraft] = useState({ body: '', key: '' })
  const message = useSendMessage(ticketId)
  return {
    body: draft.body,
    error: message.error,
    isSending: message.isPending,
    edit: (body: string) => setDraft({ body, key: crypto.randomUUID() }),
    send: () => message.mutate({ ...draft, kind }, { onSuccess: () => setDraft({ body: '', key: '' }) }),
  }
}

export type Draft = ReturnType<typeof useDraft>
