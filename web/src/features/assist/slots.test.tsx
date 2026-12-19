import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { F1_HANDOFF_BRIEF, F1_RUN_DETAIL } from '@/api/fixtures/agent/f1'
import { AgentBriefPanel, AgentTracePanel, BulkPlanPanel, CopilotActions } from './slots'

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

test('CopilotActions runs summarise, next best action, draft reply (with copy), and investigate', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined)
  Object.defineProperty(navigator, 'clipboard', {
    value: { writeText },
    configurable: true,
  })

  renderWithQuery(<CopilotActions ticketId="tkt_10988" />)

  expect(screen.queryByText(/coming soon/i)).not.toBeInTheDocument()
  const summariseBtn = screen.getByRole('button', { name: 'Summarise' })
  expect(summariseBtn).toBeEnabled()

  fireEvent.click(summariseBtn)
  expect(await screen.findByText('Case summary')).toBeInTheDocument()
  expect(screen.getByText(/Kapoor refund has not arrived/i)).toBeInTheDocument()
  expect(screen.getByText(/Booking TBOH-415907 is cancelled/i)).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Next best action' }))
  expect(await screen.findByText('Recommended options')).toBeInTheDocument()
  expect(screen.getByText(/Chase refund RF-77120/i)).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Draft reply' }))
  const copyBtn = await screen.findByRole('button', { name: /Copy draft/i })
  expect(screen.getByText(/Refund RF-77120 for booking TBOH-415907/i)).toBeInTheDocument()
  fireEvent.click(copyBtn)
  expect(writeText).toHaveBeenCalledWith(expect.stringContaining('RF-77120'))
  expect(await screen.findByRole('button', { name: /Copied/i })).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Investigate' }))
  expect(await screen.findByText('Investigation complete')).toBeInTheDocument()
})

test('CopilotActions resets output when ticketId changes', async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const { rerender } = render(
    <QueryClientProvider client={client}>
      <CopilotActions ticketId="tkt_10988" />
    </QueryClientProvider>,
  )

  fireEvent.click(screen.getByRole('button', { name: 'Summarise' }))
  expect(await screen.findByText('Case summary')).toBeInTheDocument()

  rerender(
    <QueryClientProvider client={client}>
      <CopilotActions ticketId="tkt_11007" />
    </QueryClientProvider>,
  )

  expect(screen.queryByText('Case summary')).not.toBeInTheDocument()
})

test('CopilotActions shows error alert on 404 and clears it when ticketId changes', async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const { rerender } = render(
    <QueryClientProvider client={client}>
      <CopilotActions ticketId="tkt_does_not_exist" />
    </QueryClientProvider>,
  )

  fireEvent.click(screen.getByRole('button', { name: 'Summarise' }))
  expect(await screen.findByRole('alert')).toBeInTheDocument()

  rerender(
    <QueryClientProvider client={client}>
      <CopilotActions ticketId="tkt_10988" />
    </QueryClientProvider>,
  )

  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

test('CopilotActions Investigate refreshes AgentBriefPanel via query invalidation', async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <CopilotActions ticketId="tkt_investigate_refresh" />
      <AgentBriefPanel ticketId="tkt_investigate_refresh" />
    </QueryClientProvider>,
  )

  expect(await screen.findByText('No agent brief for this ticket')).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Investigate' }))
  expect(await screen.findByText('Investigation complete')).toBeInTheDocument()
  expect(await screen.findByText(/Copilot investigation verified refund RF-77120/i)).toBeInTheDocument()
})

test('BulkPlanPanel renders affected bookings with quotes, charges, and copyable drafts', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined)
  Object.defineProperty(navigator, 'clipboard', {
    value: { writeText },
    configurable: true,
  })

  renderWithQuery(<BulkPlanPanel disruptionId="dsr_dxb" />)

  expect(await screen.findByText('TBOH-418230')).toBeInTheDocument()
  expect(screen.getByText('TBOH-500101')).toBeInTheDocument()
  expect(screen.getByText('2 affected bookings')).toBeInTheDocument()
  expect(screen.getByText('qte_dxb_418230')).toBeInTheDocument()
  expect(screen.getByText('₹18,400.00')).toBeInTheDocument()
  expect(screen.getByText('Request a force-majeure waiver, then cancel')).toBeInTheDocument()
  expect(screen.getByText('Free cancellation under current policy')).toBeInTheDocument()
  expect(screen.getByText(/Requires supplier waiver approval/i)).toBeInTheDocument()

  const copyButtons = screen.getAllByRole('button', { name: /Copy draft/i })
  expect(copyButtons.length).toBe(2)
  fireEvent.click(copyButtons[0])
  expect(writeText).toHaveBeenCalledWith(expect.stringContaining('TBOH-418230'))
  expect(await screen.findByRole('button', { name: /Copied/i })).toBeInTheDocument()
})

test('BulkPlanPanel shows empty state on 404', async () => {
  renderWithQuery(<BulkPlanPanel disruptionId="dsr_does_not_exist" />)

  expect(await screen.findByText('No bulk plan available for this disruption')).toBeInTheDocument()
})

test('BulkPlanPanel shows error alert on server failure', async () => {
  renderWithQuery(<BulkPlanPanel disruptionId="dsr_server_error" />)

  expect(await screen.findByRole('alert')).toBeInTheDocument()
})
