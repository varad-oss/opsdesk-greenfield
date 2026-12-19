import { useQuery } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'
import { api } from '@/api/client'
import type { components } from '@/api/generated/travel'
import { getSession, onSessionChange } from '@/api/session'
import { STAFF } from '@/app/routes'

export type Disruption = components['schemas']['Disruption']

export const labels: Record<Disruption['kind'], string> = {
  airspace_closure: 'Airspace closure',
  flight_cancellations: 'Flight cancellations',
  weather: 'Severe weather',
  strike: 'Strike',
}

export function useDisruptions() {
  const user = useSyncExternalStore(onSessionChange, getSession)?.principal
  const staff = !!user && STAFF.includes(user.role)
  const scope = ['travel', user?.role, user?.user_id, user?.agency_id]
  const query = useQuery({
    queryKey: [...scope, 'disruptions'],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/travel/disruptions', { signal })).data,
    enabled: staff,
    staleTime: 15_000,
    refetchInterval: 60_000,
  })
  return { staff, scope, role: user?.role, query, alerts: staff && !query.error ? query.data ?? [] : [] }
}
