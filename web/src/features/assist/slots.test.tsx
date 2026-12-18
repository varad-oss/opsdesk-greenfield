import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { F1_HANDOFF_BRIEF } from '@/api/fixtures/agent/f1'
import { AgentBriefPanel } from './slots'

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

test('AgentBriefPanel renders brief sections for a known ticket', async () => {
  renderWithQuery(<AgentBriefPanel ticketId={F1_HANDOFF_BRIEF.ticket_id} />)

  expect(await screen.findByText(F1_HANDOFF_BRIEF.intent)).toBeInTheDocument()
  expect(screen.getByText('TBOH-415907')).toBeInTheDocument()
  expect(screen.getByText('₹42,750.00')).toBeInTheDocument()
  expect(screen.getByText('Confidence 96%')).toBeInTheDocument()
  expect(screen.getByText(F1_HANDOFF_BRIEF.current_state)).toBeInTheDocument()
  expect(screen.getByText(F1_HANDOFF_BRIEF.recommended_next_steps![0])).toBeInTheDocument()
})

test('AgentBriefPanel shows empty state message on 404', async () => {
  renderWithQuery(<AgentBriefPanel ticketId="tkt_does_not_exist" />)

  expect(await screen.findByText('No agent brief for this ticket')).toBeInTheDocument()
})
