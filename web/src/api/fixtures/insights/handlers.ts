import { http, HttpResponse } from 'msw'
import type { components } from '@/api/generated/insights'
import { demoTickets } from '../cases/tickets'

type Theme = components['schemas']['Theme']

// Which of the demo tickets each theme is about, by intent.
const demoThemes = (): (Theme & { intents: string[] })[] => [
  {
    id: 'thm_refund_delay',
    label: 'refund delay',
    description: 'Refunds that take longer than promised.',
    created_by: 'human',
    ticket_count_7d: 2,
    trend: 'up',
    sample_ticket_ids: [],
    intents: ['refund_status'],
  },
  {
    id: 'thm_overbooking',
    label: 'overbooking',
    description: 'Hotels that cannot honour a booking.',
    created_by: 'human',
    ticket_count_7d: 1,
    trend: 'flat',
    sample_ticket_ids: [],
    intents: ['overbooking_relocation'],
  },
]
let themes = demoThemes()

/** Tests call this first, so that one test never sees the changes of another. */
export function resetInsights() {
  themes = demoThemes()
}

export const handlers = [
  http.get('*/api/v1/insights/themes', () => HttpResponse.json(themes.map(({ intents: _, ...theme }) => theme))),
  http.get('*/api/v1/insights/themes/:id/tickets', ({ params }) => {
    const intents = themes.find((theme) => theme.id === params.id)?.intents ?? []
    const items = demoTickets().filter((ticket) => intents.includes(ticket.intent_code ?? ''))
    return HttpResponse.json({ items, next_cursor: null })
  }),
  http.post('*/api/v1/insights/themes/:id/product-link', async ({ params, request }) => {
    const body = (await request.json()) as components['schemas']['NewProductLink']
    const theme = themes.find((candidate) => candidate.id === params.id)!
    theme.product_link = {
      ...body,
      theme_id: theme.id,
      created_by: { type: 'user', id: 'usr_vikram', display_name: 'Vikram' },
      created_at: new Date().toISOString(),
    }
    return HttpResponse.json(theme.product_link)
  }),
  http.post('*/api/v1/insights/recompute', () => HttpResponse.json({ job_id: 'job_mock' })),
]
