import type { components } from '@/api/generated/agent'
import type {
  AgentStreamEvent as GeneratedAgentStreamEvent,
  DocumentAnalyzedData,
  RunWaitingData,
} from '@/api/generated/agent-stream'

export type Money = components['schemas']['Money']
export type SourceRef = components['schemas']['SourceRef']
export type SourceKind = SourceRef['kind']
export type Stage = components['schemas']['AgentRun']['stage']
export type OperationType = components['schemas']['LedgerOperation']['type']
export type OperationState = components['schemas']['LedgerOperation']['state']

export type AgentSession = components['schemas']['AgentSession']
export type AgentMessage = components['schemas']['AgentMessage']
export type AgentRun = components['schemas']['AgentRun']
export type AgentStep = components['schemas']['AgentStep']
export type CaseIssue = components['schemas']['CaseIssue']
export type Finding = components['schemas']['Finding']
export type ResolutionOption = components['schemas']['ResolutionOption']
export type ConsentCondition = components['schemas']['ConsentCondition']
export type ConsentRequest = components['schemas']['ConsentRequest']
export type LedgerQuote = components['schemas']['LedgerQuote']
export type LedgerOperation = components['schemas']['LedgerOperation']
export type AssistDocument = components['schemas']['AssistDocument']
export type HandoffBrief = components['schemas']['HandoffBrief']
export type AssistSessionView = components['schemas']['AssistSessionView']
export type RunDetail = components['schemas']['RunDetail']
export type EvalSummary = components['schemas']['EvalSummary']
export type CopilotAsk = components['schemas']['CopilotAsk']
export type CopilotAction = CopilotAsk['ask']
export type RunStarted = components['schemas']['RunStarted']
export type BulkPlanItem = components['schemas']['BulkPlanItem']
export type BulkPlan = components['schemas']['BulkPlan']

// Keep existing feature aliases so imports stay stable.
export type Quote = LedgerQuote
export type Operation = LedgerOperation
export type AgentRunDetail = RunDetail
export type EvalLatest = EvalSummary

export type DocumentAnalysis = DocumentAnalyzedData
export type RunWaiting = RunWaitingData
export type AgentStreamEvent = GeneratedAgentStreamEvent
