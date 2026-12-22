import { useQuery } from '@tanstack/react-query'
import { api } from './client'

/**
 * Agency names by ID, for any screen that only has an `agency_id`. Shares its cache with the
 * operations screens, and falls back to nothing (not the ID) while loading or when unknown.
 */
export function useAgencyName() {
  const agencies = useQuery({
    queryKey: ['ops', 'agencies'],
    queryFn: async () => {
      const items: { id: string; name: string }[] = []
      let cursor: string | undefined
      do {
        const { data } = await api.GET('/api/v1/agencies', { params: { query: { limit: 200, cursor } } })
        items.push(...data!.items)
        cursor = data!.next_cursor ?? undefined
      } while (cursor)
      return items
    },
    staleTime: 5 * 60_000,
  })
  return (id: string): string | null => agencies.data?.find((agency) => agency.id === id)?.name ?? null
}
