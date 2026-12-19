import { fetchEventSource } from '@microsoft/fetch-event-source'
import { useEffect, useRef } from 'react'
import { API_BASE_URL, ApiError, toApiError } from '@/api/client'
import { getSession, setSession } from '@/api/session'
import type { AgentStreamEvent } from './types'

export type StreamEnvelope = AgentStreamEvent & { sse_id?: string }

type UseAssistStreamOptions = {
  onEvent: (event: StreamEnvelope) => void
  onReconnect?: () => void
}

/**
 * The assistant's session stream. Unlike the shared useSse it also reconnects after a clean close
 * (the server ends the stream when a run finishes), passes the stream `id` on for replay dedupe,
 * and calls onReconnect on every reopen so the page can refetch the session view.
 */
export function useAssistStream(path: string | null, options: UseAssistStreamOptions): void {
  const latest = useRef(options)
  useEffect(() => {
    latest.current = options
  })

  useEffect(() => {
    if (!path) return
    const controller = new AbortController()
    let opened = false
    fetchEventSource(API_BASE_URL + path, {
      signal: controller.signal,
      openWhenHidden: true,
      headers: { Authorization: `Bearer ${getSession()?.access_token ?? ''}` },
      async onopen(response) {
        if (response.ok) {
          if (opened) latest.current.onReconnect?.()
          opened = true
          return
        }
        if (response.status === 401) setSession(null)
        const error = await toApiError(response)
        if (response.status < 500) throw error
        throw new Error(error.message)
      },
      onmessage(message) {
        if (!message.data) return
        latest.current.onEvent({
          event: message.event,
          data: JSON.parse(message.data),
          sse_id: message.id || undefined,
        } as StreamEnvelope)
      },
      onclose() {
        throw new Error('stream closed') // retried by onerror, with Last-Event-ID
      },
      onerror(error) {
        if (error instanceof ApiError) throw error // refused: stop retrying
        // otherwise retry after the server's `retry:` interval
      },
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) console.error('Assistant event stream stopped', error)
    })
    return () => controller.abort()
  }, [path])
}
