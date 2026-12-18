import { createElement } from 'react'
import { type AppRoute, STAFF } from '@/app/routes'
import { AssistantHome } from './AssistantHome'
import { AssistantPage } from './AssistantPage'
import { EvalsPage } from './EvalsPage'
import { RunTracePage } from './RunTracePage'

export { AgentBriefPanel, AgentTracePanel, BulkPlanPanel, CopilotActions } from './slots'
export type * from './types'

export const routes: AppRoute[] = [
  {
    path: '/agency/assist',
    element: createElement(AssistantHome),
    roles: ['agency_user'],
    nav: { label: 'Assistant', section: 'agency', order: 1 },
  },
  {
    path: '/agency/assist/:sessionId',
    element: createElement(AssistantPage),
    roles: ['agency_user'],
  },
  {
    path: '/ops/agent/runs/:runId',
    element: createElement(RunTracePage),
    roles: STAFF,
  },
  {
    path: '/ops/evals',
    element: createElement(EvalsPage),
    roles: STAFF,
    nav: { label: 'Agent evals', section: 'ops', order: 90 },
  },
]
