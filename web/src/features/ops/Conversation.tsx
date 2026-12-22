import { type ReactNode, useId } from 'react'
import { Badge, Button, cn, humanizeText, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger, Textarea } from '@/design'
import { type Ticket, useMessages } from './api'
import type { Draft } from './drafts'
import { formatTime } from './format'
import { LoadError } from './parts'
import { SavedReplies } from './SavedReplies'

/** The request and every message on the ticket. The API leaves internal notes out for agency users. */
export function Thread({ ticket, requester }: { ticket: Ticket; requester: string }) {
  const messages = useMessages(ticket.id)
  return (
    <>
      <ol aria-label="Conversation" className="space-y-3">
        <Entry
          author={requester}
          at={ticket.created_at}
          // The assistant and the system write this from status codes; a person's own words stay as typed.
          body={ticket.created_via === 'assistant' || ticket.created_via === 'system' ? humanizeText(ticket.description) : ticket.description}
        />
        {messages.data?.map((message) => (
          <Entry
            key={message.id}
            author={message.author.display_name}
            at={message.created_at}
            body={message.body}
            internal={message.kind === 'internal'}
          />
        ))}
      </ol>
      {messages.isPending && <Skeleton className="h-20" />}
      {messages.isError && <LoadError error={messages.error} retry={() => void messages.refetch()} />}
    </>
  )
}

type Props = { ticket: Ticket; requester: string; reply: Draft; note: Draft }

export function Conversation({ ticket, requester, reply, note }: Props) {
  return (
    <div className="space-y-4">
      <Thread ticket={ticket} requester={requester} />
      <Tabs defaultValue="reply" className="rounded-lg border border-line bg-surface p-4">
        <TabsList aria-label="Write">
          <TabsTrigger value="reply">Reply</TabsTrigger>
          <TabsTrigger value="note">Internal note</TabsTrigger>
        </TabsList>
        <TabsContent value="reply" className="space-y-3 pt-3">
          <SavedReplies ticket={ticket} draft={reply} />
          <Composer draft={reply} label="Reply to the agency" action="Send reply">
            The agency sees this.
          </Composer>
        </TabsContent>
        <TabsContent value="note" className="pt-3">
          <Composer draft={note} label="Internal note" action="Add note" className="bg-warning-soft">
            Only the operations team sees this.
          </Composer>
        </TabsContent>
      </Tabs>
    </div>
  )
}

function Entry({ author, at, body, internal }: { author: string; at: string; body: string; internal?: boolean }) {
  return (
    <li className={cn('rounded-lg border border-line bg-surface p-4 text-sm', internal && 'bg-warning-soft')}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{author}</span>
        {internal && <Badge tone="warning">Internal note</Badge>}
        <time dateTime={at} className="ml-auto text-xs text-muted tabular-nums">
          {formatTime(at)}
        </time>
      </div>
      <p className="mt-1.5 max-w-prose break-words whitespace-pre-wrap">{body}</p>
    </li>
  )
}

type ComposerProps = { draft: Draft; label: string; action: string; className?: string; children: ReactNode }

export function Composer({ draft, label, action, className, children }: ComposerProps) {
  const id = useId()
  return (
    <form
      className="space-y-2"
      onSubmit={(event) => {
        event.preventDefault()
        draft.send()
      }}
    >
      <Textarea
        aria-label={label}
        aria-describedby={id}
        className={className}
        maxLength={10_000}
        value={draft.body}
        readOnly={draft.isSending}
        onChange={(event) => draft.edit(event.target.value)}
      />
      {draft.error && (
        <p role="alert" className="text-sm text-danger">
          {draft.error.message}
        </p>
      )}
      <div className="flex items-center justify-between gap-3">
        <p id={id} className="text-xs text-muted">
          {children}
        </p>
        <Button type="submit" size="sm" disabled={!draft.body.trim() || draft.isSending}>
          {action}
        </Button>
      </div>
    </form>
  )
}
