import { useQuery } from '@tanstack/react-query'
import { RefreshCw, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { api } from '@/api/client'
import { useAgencyName } from '@/api/names'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, EmptyState, PageHeader, Panel, Skeleton, Textarea } from '@/design'
import { decide, useApprovals, useClock, useLedgerAction, useOperator, type Approval } from './ledger'
import { consentRecorder, OperationDetails } from './QuoteDetails'

function TicketLink({ ticketId }: { ticketId: string }) {
  const { scope } = useOperator()
  const { data: number } = useQuery({
    queryKey: ['travel', ...scope, 'approval-ticket', ticketId],
    queryFn: async ({ signal }) => (await api.GET('/api/v1/tickets/{ticket_id}', {
      params: { path: { ticket_id: ticketId } }, signal,
    })).data!.ticket_number,
    staleTime: 5 * 60_000,
    retry: false,
  })
  return <Link className="text-sm text-accent-strong hover:underline" to={'/ops/tickets/' + ticketId}>
    Open ticket{number && ' ' + number}
  </Link>
}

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
    <CardHeader className="flex-wrap gap-2">
      <CardTitle className="text-base">{agencyName(op.agency_id) ?? 'Agency'}</CardTitle>
      {op.ticket_id && <TicketLink ticketId={op.ticket_id} />}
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
      {save.error && <p role="alert" className="text-danger">We couldn't confirm your decision. Refresh the queue before trying again.</p>}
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
    <PageHeader title="Approvals"
      meta={query.data && <Badge tone="warning">{pending.length}{query.hasNextPage && '+'} waiting</Badge>}
      description="Check the agency's consent, supplier terms and quoted amounts before you decide."
      actions={<Button variant="secondary" disabled={query.isFetching} onClick={() => void query.refetch()}>
        <RefreshCw aria-hidden />Refresh
      </Button>} />
    {query.error ? <p role="alert">We couldn't load approvals. Select Refresh to try again.</p> : query.isPending ? <Skeleton className="h-48" /> :
      !pending.length ? <Panel><EmptyState icon={ShieldCheck} title="No pending approvals">
        A charge or refund above the approval limit appears here as soon as the agency agrees to it.</EmptyState></Panel> :
        pending.map(request => <Review key={[...scope, request.id, request.operation.quote.id].join('/')}
          request={request} userId={userId} now={now} />)}
    {query.hasNextPage && <Button variant="secondary" disabled={query.isFetching}
      onClick={() => void query.fetchNextPage()}>Load more approvals</Button>}
  </div>
}
