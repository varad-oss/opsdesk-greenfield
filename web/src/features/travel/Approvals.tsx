import { RefreshCw, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { useAgencyName } from '@/api/names'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, EmptyState, Panel, Skeleton, Textarea } from '@/design'
import { decide, useApprovals, useClock, useLedgerAction, useOperator, type Approval } from './ledger'
import { consentRecorder, OperationDetails } from './QuoteDetails'

function Review({ request, userId, now }: { request: Approval; userId: string; now: number }) {
  const op = request.operation
  const agencyName = useAgencyName()
  const [note, setNote] = useState('')
  const [choice, setChoice] = useState<'approve' | 'reject'>()
  const save = useLedgerAction((action: 'approve' | 'reject') => decide(request.id, action, note))
  const expired = Date.parse(op.quote.valid_until) <= now
  const involved = [op.created_by, consentRecorder(op)].some(actor =>
    actor?.id === userId || actor?.on_behalf_of === userId)
  return <Card>
    <CardHeader>
      <CardTitle className="text-base">{agencyName(op.agency_id) ?? 'Agency'}</CardTitle>
      {op.ticket_id && <Link className="text-sm text-accent hover:underline" to={'/ops/tickets/' + op.ticket_id}>
        Open ticket</Link>}
    </CardHeader>
    <CardContent className="space-y-4 text-sm">
      <p>{request.reason}</p>
      <OperationDetails op={op} expired={expired} />
      {involved && <p className="rounded-md border border-warning-line bg-warning-soft px-3 py-2 text-ink">Another manager must approve. You opened this operation or recorded consent.</p>}
      {expired ? <p>Request a fresh quote on the ticket.</p> :
        <fieldset className="space-y-3" disabled={save.isPending || save.isSuccess}>
          {!choice ? <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={involved} onClick={() => setChoice('approve')}>Approve</Button>
            <Button size="sm" variant="secondary" onClick={() => setChoice('reject')}>Reject</Button>
          </div> : <>
            <label className="block">Decision note
              <Textarea required maxLength={1000} value={note} onChange={e => setNote(e.target.value)} />
            </label>
            <p>{choice === 'approve' ? 'Staff must still submit this change to the supplier.' :
              'Rejecting withdraws this operation.'}</p>
            <div className="flex gap-2">
              <Button size="sm" variant={choice === 'approve' ? 'primary' : 'danger'}
                disabled={!note.trim() || (choice === 'approve' && involved)}
                onClick={() => save.mutate(choice)}>
                {choice === 'approve' ? 'Confirm approval' : 'Confirm rejection'}
              </Button>
              <Button variant="ghost" size="sm" onClick={() => { setChoice(undefined); setNote(''); save.reset() }}>Back</Button>
            </div>
          </>}
        </fieldset>}
      {save.error && <p role="alert" className="text-danger">{save.error.message}</p>}
    </CardContent>
  </Card>
}

export function ApprovalsPage() {
  const { canApprove, userId, scope } = useOperator()
  const query = useApprovals()
  const now = useClock()
  if (!canApprove || !userId) return <Panel><EmptyState icon={ShieldCheck} title="Manager access required">
    Only escalation managers and operations leads approve charges and refunds.</EmptyState></Panel>
  const pending = query.data?.pages.flatMap(page => page.items) ?? []
  return <div className="max-w-[47.5rem] space-y-5">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 className="flex items-center gap-2 text-xl font-[650] tracking-tight sm:text-2xl">Approvals
          {query.data && <Badge tone="warning">{pending.length}{query.hasNextPage && '+'} waiting</Badge>}
        </h1>
        <p className="text-sm text-muted">Charges and refunds above the limit wait here for a manager. Check the agency’s
          consent, the supplier’s terms and the quoted amounts.</p>
      </div>
      <Button variant="secondary" disabled={query.isFetching} onClick={() => void query.refetch()}>
        <RefreshCw aria-hidden />Refresh
      </Button>
    </header>
    {query.error ? <p role="alert">{query.error.message}</p> : query.isPending ? <Skeleton className="h-48" /> :
      !pending.length ? <Panel><EmptyState icon={ShieldCheck} title="No pending approvals">
        A charge or refund above the approval limit appears here as soon as the agency agrees to it.</EmptyState></Panel> :
        pending.map(request => <Review key={[...scope, request.id, request.operation.quote.id].join('/')}
          request={request} userId={userId} now={now} />)}
    {query.hasNextPage && <Button variant="secondary" disabled={query.isFetching}
      onClick={() => void query.fetchNextPage()}>Load more approvals</Button>}
  </div>
}
