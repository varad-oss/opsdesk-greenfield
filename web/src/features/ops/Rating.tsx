import { useState } from 'react'
import { Button, Card, CardContent, CardHeader, CardTitle, Textarea } from '@/design'
import { useRate, useRating } from './api'

const SCORES = [1, 2, 3, 4, 5]

/** For the agency, once its ticket is resolved. */
export function RateTicket({ ticketId }: { ticketId: string }) {
  const given = useRating(ticketId)
  const rate = useRate(ticketId)
  const [editing, setEditing] = useState(false)
  const [score, setScore] = useState<number>()
  const [comment, setComment] = useState('')
  if (given.data === undefined) return null // an extra: the ticket works without it

  if (given.data && !editing) {
    const { score: before, comment: said } = given.data
    const change = () => {
      setScore(before)
      setComment(said ?? '')
      setEditing(true)
    }
    return (
      <div className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-line bg-surface p-4 text-sm">
        <div>
          <p className="font-medium">You rated this {before} out of 5</p>
          {said && <p className="break-words text-muted">{said}</p>}
        </div>
        <Button variant="secondary" size="sm" onClick={change}>
          Change rating
        </Button>
      </div>
    )
  }
  return (
    <form
      aria-label="How did we do?"
      className="space-y-3 rounded-lg border border-line bg-surface p-4 text-sm"
      onSubmit={(event) => {
        event.preventDefault()
        if (score) rate.mutate({ score, comment: comment.trim() || null }, { onSuccess: () => setEditing(false) })
      }}
    >
      <fieldset>
        <legend className="font-medium">How did we do?</legend>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <span className="text-muted">Poor</span>
          {SCORES.map((value) => (
            <label
              key={value}
              className="flex cursor-pointer items-center gap-1.5 rounded-md border border-line px-3 py-1.5 has-checked:border-accent has-checked:bg-accent-soft"
            >
              <input
                type="radio"
                name="score"
                className="accent-accent"
                checked={score === value}
                onChange={() => setScore(value)}
              />
              {value}
            </label>
          ))}
          <span className="text-muted">Very good</span>
        </div>
      </fieldset>
      <label className="block space-y-1">
        <span>Comment (optional)</span>
        <Textarea maxLength={1000} value={comment} onChange={(event) => setComment(event.target.value)} />
      </label>
      {rate.error && (
        <p role="alert" className="text-danger">
          {rate.error.message}
        </p>
      )}
      <Button type="submit" size="sm" disabled={!score || rate.isPending}>
        Send rating
      </Button>
    </form>
  )
}

/** For staff. Nothing shows until the agency has rated the ticket. */
export function GivenRating({ ticketId }: { ticketId: string }) {
  const { data } = useRating(ticketId)
  if (!data) return null
  return (
    <Card aria-labelledby="ticket-rating">
      <CardHeader>
        <CardTitle id="ticket-rating">The agency rated this {data.score} out of 5</CardTitle>
      </CardHeader>
      {data.comment && <CardContent className="break-words">{data.comment}</CardContent>}
    </Card>
  )
}
