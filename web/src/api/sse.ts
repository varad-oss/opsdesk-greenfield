import { fetchEventSource } from '@microsoft/fetch-event-source'
import { useEffect, useRef } from 'react'
import { API_BASE_URL, ApiError, toApiError } from './client'
import { getSession, setSession } from './session'

export type SseHandlers = Record<string, (data: never) => void>

/**
 * Subscribes to a server-sent event stream with the bearer token, keyed by event name:
 * useSse('/api/v1/events/stream', { 'cases.ticket.created': (event: EventEnvelope) => ... })
 * Pass null to stay disconnected. Dropped and closed connections are retried, resuming after the
 * last event received (an event can arrive twice); refused ones are not.
 */
export function useSse(path: string | null, handlers: SseHandlers): void {
  const latest = useRef(handlers)
  useEffect(() => {
    latest.current = handlers
  })

  useEffect(() => {
    if (!path) return
    const controller = new AbortController()
    fetchEventSource(API_BASE_URL + path, {
      signal: controller.signal,
      openWhenHidden: true,
      headers: { Authorization: `Bearer ${getSession()?.access_token ?? ''}` },
      async onopen(response) {
        if (response.ok) return
        if (response.status === 401) setSession(null)
        const error = await toApiError(response)
        if (response.status < 500) throw error
        throw new Error(error.message)
      },
      onmessage(message) {
        if (!message.data) return
        const handle = latest.current[message.event || 'message'] as ((data: unknown) => void) | undefined
        handle?.(JSON.parse(message.data))
      },
      onclose() {
        throw new Error('The server closed the stream') // reconnect; the library adds Last-Event-ID
      },
      onerror(error) {
        if (error instanceof ApiError) throw error // stops retrying
        return 2000
      },
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) console.error('Event stream stopped', error)
    })
    return () => controller.abort()
  }, [path])
}
