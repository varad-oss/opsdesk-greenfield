import { useId } from 'react'
import { useSearchParams } from 'react-router'
import { useAuth } from '@/app/auth'
import { PageHeader, Select } from '@/design'
import { type Queue, useIntents } from './api'
import { REGION } from './format'
import { TicketList } from './QueuePage'

/** Every unfinished ticket of one region or one type of request, whoever has it. The choice is in the address. */
export function BrowsePage() {
  const id = useId()
  const { principal } = useAuth()
  const { intents } = useIntents()
  const [params, setParams] = useSearchParams()
  const view = (params.get('view') ?? `region:${principal?.region ?? 'india'}`) as Queue

  return (
    <div className="space-y-4">
      <PageHeader title="Browse" description="Look through tickets by region or by type of request." />
      <div className="max-w-xs space-y-1">
        <label htmlFor={id} className="text-sm font-medium">
          Show tickets for
        </label>
        <Select id={id} value={view} onChange={(event) => setParams({ view: event.target.value }, { replace: true })}>
          <optgroup label="Region">
            {Object.entries(REGION).map(([code, label]) => (
              <option key={code} value={`region:${code}`}>
                {label}
              </option>
            ))}
          </optgroup>
          <optgroup label="Type of request">
            {intents.map((intent) => (
              <option key={intent.code} value={`intent:${intent.code}`}>
                {intent.label}
              </option>
            ))}
          </optgroup>
        </Select>
      </div>
      <TicketList view={view} label="Tickets" empty="No unfinished tickets here" hint="Choose another region or type." owner />
    </div>
  )
}
