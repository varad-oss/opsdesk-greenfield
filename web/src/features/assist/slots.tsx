// Placeholders for the ticket workspace slots (contract section 15.2). Names and props are frozen.
import { ComingSoon } from '@/design'

export const AgentBriefPanel = (_: { ticketId: string }) => <ComingSoon title="Agent brief" />
export const AgentTracePanel = (_: { ticketId?: string; runId?: string }) => <ComingSoon title="Agent trace" />
export const CopilotActions = (_: { ticketId: string }) => <ComingSoon title="Copilot" />
export const BulkPlanPanel = (_: { disruptionId: string }) => <ComingSoon title="Bulk plan" />
