import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { expect, test } from 'vitest'
import { setSession } from '@/api/session'
import { server } from '@/mocks/server'
import { PolicyLookup } from './PolicyLookup'

function login(role: 'ops_agent' | 'agency_user') {
  setSession({ access_token: 'test', expires_at: '2030-01-01T00:00:00Z', principal: {
    role, user_id: 'usr_' + role, display_name: 'Tester', supplier_id: null,
    acting_as: 'human', region: null, agency_id: role === 'agency_user' ? 'agy_mns' : null,
  } })
}

test('looks up a policy by phrase and date, drops prior results and clears on sign-out', async () => {
  login('ops_agent')
  const queries: string[] = []
  server.use(http.get('*/api/v1/knowledge/search', ({ request }) => {
    const params = new URL(request.url).searchParams
    queries.push(params.toString())
    return HttpResponse.json(params.get('q') === 'waiver' ? [{
      chunk_id: 'kbc_waivers_1', title: 'Waivers', version: 'v1', section: 'waiver.force_majeure.airspace',
      text: 'Ask for the airline notice.', source: { label: 'Demo terms · v1 · effective 2025-01-01' },
    }] : [])
  }))
  const user = userEvent.setup()
  render(<QueryClientProvider client={new QueryClient()}><PolicyLookup /></QueryClientProvider>)
  await user.click(screen.getByText('Look up policy'))
  expect(queries).toHaveLength(0)
  const keywords = screen.getByLabelText('Policy keywords')
  await user.type(keywords, 'waiver')
  await user.type(screen.getByLabelText(/Effective on/), '2026-12-18')
  await user.click(screen.getByRole('button', { name: 'Search policies' }))
  expect(await screen.findByText('Ask for the airline notice.')).toBeVisible()
  expect(screen.getByText(/effective 2025-01-01/)).toBeVisible()
  expect(queries).toEqual(['q=waiver&effective_at=2026-12-18'])
  await user.clear(keywords)
  await user.type(keywords, 'unknown{Enter}')
  expect(await screen.findByText(/No policies found/)).toBeVisible()
  expect(screen.queryByText('Ask for the airline notice.')).toBeNull()
  act(() => login('agency_user'))
  expect(screen.queryByText('Look up policy')).toBeNull()
  act(() => login('ops_agent'))
  expect(screen.getByLabelText('Policy keywords')).toHaveValue('')
})
