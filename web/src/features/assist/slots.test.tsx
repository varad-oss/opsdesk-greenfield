import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { F1_HANDOFF_BRIEF, F1_RUN_DETAIL } from '@/api/fixtures/agent/f1'
import { AgentBriefPanel, AgentTracePanel } from './slots'

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

test('AgentBriefPanel renders all brief sections including sources checked', async () => {
  renderWithQuery(<AgentBriefPanel ticketId={F1_HANDOFF_BRIEF.ticket_id} />)

  expect(await screen.findByText(F1_HANDOFF_BRIEF.intent)).toBeInTheDocument()
  expect(screen.getByText('TBOH-415907')).toBeInTheDocument()
  expect(screen.getByText('Evidence')).toBeInTheDocument()
  expect(screen.getByText('Sources checked')).toBeInTheDocument()
  expect(screen.getByText('Booking system · TBOH-418230')).toBeInTheDocument()
  expect(screen.getByText(F1_HANDOFF_BRIEF.policies![0])).toBeInTheDocument()
  expect(screen.getByText('₹42,750.00')).toBeInTheDocument()
  expect(screen.getByText(F1_HANDOFF_BRIEF.actions_taken![0])).toBeInTheDocument()
  expect(screen.getByText('Confidence 96%')).toBeInTheDocument()
  expect(screen.getByText(F1_HANDOFF_BRIEF.current_state)).toBeInTheDocument()
  expect(screen.getByText(F1_HANDOFF_BRIEF.unresolved![0])).toBeInTheDocument()
  expect(screen.getByText(F1_HANDOFF_BRIEF.recommended_next_steps![0])).toBeInTheDocument()
})

test('AgentBriefPanel shows empty state message on 404', async () => {
  renderWithQuery(<AgentBriefPanel ticketId="tkt_does_not_exist" />)

  expect(await screen.findByText('No agent brief for this ticket')).toBeInTheDocument()
})

test('AgentTracePanel lists runs for ticketId and highlights guardrail steps', async () => {
  const { container } = renderWithQuery(<AgentTracePanel ticketId={F1_HANDOFF_BRIEF.ticket_id} />)

  expect(await screen.findByText(`Run ${F1_RUN_DETAIL.run.id}`)).toBeInTheDocument()
  expect(screen.getByText('quote_and_consent_gate')).toBeInTheDocument()
  expect(screen.getByText('guardrail')).toBeInTheDocument()

  const guardrailRows = container.querySelectorAll('tr[data-guardrail="true"]')
  expect(guardrailRows.length).toBe(1)
})

test('AgentTracePanel shows empty state when ticket has no runs', async () => {
  renderWithQuery(<AgentTracePanel ticketId="tkt_no_runs" />)

  expect(await screen.findByText('No agent run linked yet')).toBeInTheDocument()
})

test('AgentTracePanel resets displayed run when ticketId changes', async () => {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  const { rerender } = render(
    <QueryClientProvider client={client}>
      <AgentTracePanel ticketId={F1_HANDOFF_BRIEF.ticket_id} />
    </QueryClientProvider>,
  )

  expect(await screen.findByText(`Run ${F1_RUN_DETAIL.run.id}`)).toBeInTheDocument()

  rerender(
    <QueryClientProvider client={client}>
      <AgentTracePanel ticketId="tkt_no_runs" />
    </QueryClientProvider>,
  )

  expect(await screen.findByText('No agent run linked yet')).toBeInTheDocument()
})
