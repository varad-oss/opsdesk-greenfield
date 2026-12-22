import { useParams } from 'react-router'
import { AgentTracePanel } from './slots'

export function RunTracePage() {
  const { runId } = useParams<{ runId: string }>()
  return (
    <div className="max-w-[75rem] space-y-4">
      <div>
        <h1 className="text-xl font-[650] tracking-tight sm:text-2xl">Agent run trace</h1>
        <p className="text-sm text-muted">Step-by-step execution log, tool latency, and source citations.</p>
      </div>
      <AgentTracePanel runId={runId} />
    </div>
  )
}
