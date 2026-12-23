import { useId } from 'react'
import { useSearchParams } from 'react-router'
import { PageHeader, Select } from '@/design'
import { type Queue, useIntents, useViewCounts } from './api'
import { REGION } from './format'
import { TicketList } from './QueuePage'

// No ticket is in the region "global" itself: the API's global view is every region, so it says so.
const REGION_LABEL: Record<string, string> = { ...REGION, global: 'Global, all regions' }

/** Every unfinished ticket, or those of one region or one type of request, whoever has them. The choice is in the
 * address. */
export function BrowsePage() {
  const id = useId()
  const { intents } = useIntents()
  const { data: counts } = useViewCounts()
  const [params, setParams] = useSearchParams()
  const view = (params.get('view') ?? 'all') as Queue
  const counted = (value: string, label: string) => {
    const count = counts?.get(value)
    return count === undefined ? label : `${label} (${count})`
  }

  return (
    <div className="space-y-4">
      <PageHeader title="Browse" description="Look through all tickets, or by region or type of request." />
      <div className="max-w-xs space-y-1">
        <label htmlFor={id} className="text-sm font-medium">
          Show tickets for
        </label>
        <Select id={id} value={view} onChange={(event) => setParams({ view: event.target.value }, { replace: true })}>
          <option value="all">{counted('all', 'All tickets')}</option>
          <optgroup label="Region">
            {Object.entries(REGION_LABEL).map(([code, label]) => (
              <option key={code} value={`region:${code}`}>
                {counted(`region:${code}`, label)}
              </option>
            ))}
          </optgroup>
          <optgroup label="Type of request">
            {intents.map((intent) => (
              <option key={intent.code} value={`intent:${intent.code}`}>
                {counted(`intent:${intent.code}`, intent.label)}
              </option>
            ))}
          </optgroup>
        </Select>
      </div>
      <TicketList view={view} label="Tickets" empty="No unfinished tickets here" hint="Choose another region or type." owner />
    </div>
  )
}
