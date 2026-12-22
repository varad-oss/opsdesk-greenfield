const format = (timeZone?: string) =>
  new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone })

/** In the reader's own time zone. */
export const formatTime = (at: string) => format().format(new Date(at))

/** Hotel deadlines are agreed in the hotel's local time, so they are always shown in it. */
export function formatHotelTime(at: string, timeZone?: string | null): string {
  if (!timeZone) return formatTime(at)
  const city = timeZone.split('/').at(-1)!.replaceAll('_', ' ')
  return `${format(timeZone).format(new Date(at))} ${city} time`
}

/** How long ago, for lists: "12 min ago", "3 h ago", then the date. Put the exact time in a title. */
export function formatAgo(at: string, now = Date.now()): string {
  const minutes = Math.round((now - Date.parse(at)) / 60_000)
  if (minutes < 1) return 'Just now'
  if (minutes < 60) return `${minutes} min ago`
  if (minutes < 24 * 60) return `${Math.floor(minutes / 60)} h ago`
  if (minutes < 48 * 60) return 'Yesterday'
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short' }).format(new Date(at))
}

export const hasPassed = (at: string) => Date.parse(at) < Date.now()

export const REGION: Record<string, string> = {
  india: 'India',
  middle_east: 'Middle East',
  southeast_asia: 'Southeast Asia',
  europe: 'Europe',
  global: 'Global',
}
