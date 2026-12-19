import { useId, useState } from 'react'
import { useAuth } from '@/app/auth'
import { Button, Card, Select } from '@/design'
import { type ExportFilters, type ExportFormat, useExportTickets, useIntents } from './api'
import { REGION } from './format'

const STATUS = { new: 'New', open: 'Open', pending: 'Pending', escalated: 'Escalated', resolved: 'Resolved', closed: 'Closed' }
const PRIORITY = { p1: 'P1', p2: 'P2', p3: 'P3', p4: 'P4' }
const FORMATS: { value: ExportFormat; label: string; hint: string }[] = [
  { value: 'csv', label: 'CSV', hint: 'Opens in a spreadsheet.' },
  { value: 'ndjson', label: 'NDJSON', hint: 'One JSON record per line, with more columns. For data tools.' },
]

/** Takes tickets out of OpsDesk: all that match, archived ones too, without a row limit. */
export function ExportsPage() {
  const { principal } = useAuth()
  const { intents } = useIntents()
  const [filters, setFilters] = useState<ExportFilters>({})
  const [format, setFormat] = useState<ExportFormat>('csv')
  const download = useExportTickets()
  const ownOnly = principal?.role === 'ops_agent'

  const pick = (name: keyof ExportFilters, label: string, options: Record<string, string>) => (
    <Pick
      label={label}
      value={filters[name] ?? ''}
      options={options}
      onChange={(value) => {
        download.reset()
        setFilters({ ...filters, [name]: value || undefined })
      }}
    />
  )

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold">Exports</h1>
        <p className="text-sm text-muted">
          {ownOnly
            ? 'The file holds only the tickets assigned to you, archived ones too.'
            : 'The file holds every ticket that matches, archived ones too. There is no row limit.'}
        </p>
      </div>
      <Card className="max-w-2xl p-4">
        <form
          className="space-y-5"
          onSubmit={(event) => {
            event.preventDefault()
            download.mutate({ format, filters })
          }}
        >
          <div className="grid gap-4 sm:grid-cols-2">
            {pick('status', 'Status', STATUS)}
            {pick('priority', 'Priority', PRIORITY)}
            {pick('region', 'Region', REGION)}
            {pick('intent_code', 'Type of request', Object.fromEntries(intents.map((i) => [i.code, i.label])))}
          </div>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">Format</legend>
            {FORMATS.map(({ value, label, hint }) => (
              <label key={value} className="flex items-start gap-2 text-sm">
                <input
                  type="radio"
                  name="format"
                  className="mt-0.5 size-4 accent-accent"
                  checked={format === value}
                  onChange={() => {
                    download.reset()
                    setFormat(value)
                  }}
                />
                <span>
                  {label}
                  <span className="block text-muted">{hint}</span>
                </span>
              </label>
            ))}
          </fieldset>
          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" disabled={download.isPending}>
              {download.isPending ? 'Preparing the file' : 'Download tickets'}
            </Button>
            {download.isSuccess && (
              <p role="status" className="text-sm text-muted">
                Downloaded {download.data}
              </p>
            )}
            {download.error && (
              <p role="alert" className="text-sm text-danger">
                The download did not finish. {download.error.message}
              </p>
            )}
          </div>
        </form>
      </Card>
    </div>
  )
}

type PickProps = { label: string; value: string; options: Record<string, string>; onChange: (value: string) => void }

function Pick({ label, value, options, onChange }: PickProps) {
  const id = useId()
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <Select id={id} value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">All</option>
        {Object.entries(options).map(([code, name]) => (
          <option key={code} value={code}>
            {name}
          </option>
        ))}
      </Select>
    </div>
  )
}
