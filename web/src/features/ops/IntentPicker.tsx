import { useId } from 'react'
import { Select } from '@/design'
import { type IntentCode, useIntents, useSuggestedIntent } from './api'

type Props = {
  value: IntentCode | ''
  onChange: (value: IntentCode | '', suggested: boolean) => void
  /** What the suggestion is based on. */
  text: string
  /** The choice for "no type", when there is one. */
  empty?: string
}

/** The type of a request, chosen from the list or taken from the suggestion for the text. */
export function IntentPicker({ value, onChange, text, empty }: Props) {
  const id = useId()
  const { intents, label } = useIntents()
  const guess = useSuggestedIntent(text).data
  const suggestion = guess && guess.code !== value ? guess : null

  return (
    <div className="space-y-2">
      <div className="space-y-1">
        <label htmlFor={id} className="text-sm font-medium">
          Type of request
        </label>
        <Select id={id} value={value} onChange={(event) => onChange(event.target.value as IntentCode | '', false)}>
          {(empty || !value) && <option value="">{empty ?? 'Not set'}</option>}
          {intents.map((intent) => (
            <option key={intent.code} value={intent.code}>
              {intent.label}
            </option>
          ))}
        </Select>
      </div>
      {suggestion && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <button
            type="button"
            aria-describedby={`${id}-why`}
            className="rounded-full bg-accent-soft px-3 py-1 text-sm font-medium text-accent-strong hover:brightness-95"
            onClick={() => onChange(suggestion.code, true)}
          >
            Use “{label(suggestion.code)}”
          </button>
          <p id={`${id}-why`} className="text-xs text-muted">
            {formatMatch(suggestion.confidence)}: {suggestion.rationale}
          </p>
        </div>
      )}
    </div>
  )
}

export const formatMatch = (confidence: number) => `${Math.round(confidence * 100)}% match`
