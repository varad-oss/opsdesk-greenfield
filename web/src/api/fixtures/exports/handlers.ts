import { http, HttpResponse } from 'msw'
import { demoTickets } from '../cases/tickets'

const COLUMNS = ['ticket_number', 'title', 'priority', 'status'] as const

// Mock files ignore the filters and hold fewer columns than the real ones.
export const handlers = [
  http.get('*/api/v1/exports/tickets.csv', () => {
    const rows = demoTickets().map((ticket) => COLUMNS.map((column) => `"${ticket[column]}"`).join(','))
    const body = [COLUMNS.join(','), ...rows].join('\r\n')
    return new HttpResponse(body, { headers: { 'Content-Type': 'text/csv' } })
  }),
  http.get('*/api/v1/exports/tickets.ndjson', () => {
    const body = demoTickets().map((ticket) => `${JSON.stringify(ticket)}\n`)
    return new HttpResponse(body.join(''), { headers: { 'Content-Type': 'application/x-ndjson' } })
  }),
]
