import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { expect, test } from 'vitest'
import { F1_EVALS_LATEST } from '@/api/fixtures/agent/f1'
import { server } from '@/mocks/server'
import { EvalsPage } from './EvalsPage'

function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <EvalsPage />
    </QueryClientProvider>,
  )
}

test('EvalsPage renders an explicit empty state on 404 without fake metrics', async () => {
  server.use(
    http.get('*/api/v1/agent/evals/latest', () =>
      HttpResponse.json(
        {
          type: 'https://opsdesk.example/problems/not_found',
          title: 'Not found',
          status: 404,
          detail: 'eval report was not found.',
          instance: '/api/v1/agent/evals/latest',
          code: 'not_found',
          trace_id: 'mock',
        },
        { status: 404, headers: { 'Content-Type': 'application/problem+json' } },
      ),
    ),
  )

  renderPage()

  expect(await screen.findByText('No evaluation report yet')).toBeInTheDocument()
  expect(screen.getByText(/python -m opsdesk\.agent\.evals --mode scripted/)).toBeInTheDocument()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  expect(screen.queryByText('100%')).not.toBeInTheDocument()
})

test('EvalsPage renders populated evaluation summary metrics on 200', async () => {
  renderPage()

  expect(await screen.findByText(F1_EVALS_LATEST.run_id)).toBeInTheDocument()
  expect(screen.getByText(`${Math.round(F1_EVALS_LATEST.pass_rate * 100)}%`)).toBeInTheDocument()
  expect(screen.getByText(F1_EVALS_LATEST.issue_f1.toFixed(2))).toBeInTheDocument()
  expect(screen.getByText('Clean')).toBeInTheDocument()
  expect(screen.getByText('₹3.40')).toBeInTheDocument()
})

test('EvalsPage shows error alert and recovers on retry for non-404 failures', async () => {
  server.use(
    http.get('*/api/v1/agent/evals/latest', () =>
      HttpResponse.json(
        {
          type: 'https://opsdesk.example/problems/internal_error',
          title: 'Internal error',
          status: 500,
          detail: 'Eval report store failed.',
          instance: '/api/v1/agent/evals/latest',
          code: 'internal_error',
          trace_id: 'mock',
        },
        { status: 500, headers: { 'Content-Type': 'application/problem+json' } },
      ),
    ),
  )

  renderPage()

  expect(await screen.findByRole('heading', { level: 1, name: 'Agent evaluations' })).toBeInTheDocument()
  expect(screen.getByRole('alert')).toHaveTextContent('Eval report store failed.')
  server.use(http.get('*/api/v1/agent/evals/latest', () => HttpResponse.json(F1_EVALS_LATEST)))
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

  expect(await screen.findByText(F1_EVALS_LATEST.run_id)).toBeInTheDocument()
})
