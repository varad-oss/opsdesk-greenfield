import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useId } from 'react'
import { api } from '@/api/client'
import type { components } from '@/api/generated/iam'
import { Select } from '@/design'

type Status = components['schemas']['Presence']['status']
const LABEL: Record<Status, string> = { online: 'Online', away: 'Away', offline: 'Offline' }
const KEY = ['presence', 'me']

/** New tickets go to people who are online, so staff say here whether they are. */
export function PresenceSelect() {
  const id = useId()
  const client = useQueryClient()
  const { data } = useQuery({ queryKey: KEY, queryFn: async () => (await api.GET('/api/v1/presence/me')).data! })
  const save = useMutation({
    mutationFn: async (status: Status) => (await api.PUT('/api/v1/presence/me', { body: { status } })).data!,
    onSuccess: (saved) => client.setQueryData(KEY, saved),
  })
  if (!data) return null
  return (
    <span>
      <label htmlFor={id} className="sr-only">
        Your status
      </label>
      <Select
        id={id}
        className="w-auto"
        value={data.status}
        disabled={save.isPending}
        aria-invalid={save.isError || undefined}
        title={save.isError ? 'Your status could not be saved. Try again.' : undefined}
        onChange={(event) => save.mutate(event.target.value as Status)}
      >
        {Object.entries(LABEL).map(([status, label]) => (
          <option key={status} value={status}>
            {label}
          </option>
        ))}
      </Select>
    </span>
  )
}
