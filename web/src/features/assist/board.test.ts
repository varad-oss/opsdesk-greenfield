import { expect, test } from 'vitest'
import { F1_CONSENT_REQUEST, F1_ISSUES, F1_OPERATION, F1_SESSION, F1_STREAM_EVENTS } from '@/api/fixtures/agent/f1'
import {
  boardReducer,
  extractClarificationCandidates,
  initialBoardState,
  operationStatusMeta,
  outcomeForIssue,
} from './board'

test('boardReducer replays F1 into 3 issues, 3 ranked cancel options, 1 pending consent, 1 handoff, and unverified operation', () => {
  const finalState = F1_STREAM_EVENTS.reduce((state, ev) => boardReducer(state, ev), initialBoardState())

  expect(finalState.issues).toHaveLength(3)
  expect(finalState.issues.map((i) => i.ordinal)).toEqual([1, 2, 3])
  expect(finalState.issues[0].entities?.booking_refs).toEqual(['TBOH-418230'])
  expect(finalState.issues[1].entities?.booking_refs).toEqual(['TBOH-415907'])
  expect(finalState.issues[2].entities?.booking_refs).toEqual(['TBOH-421664'])
  expect(finalState.issues[2].intent_code).toBe('reconfirmation')
  expect(finalState.issues[2].explicit_request).toBe('information')

  const cancelOptions = finalState.options.filter((o) => o.issue_id === 'iss_f1_1')
  expect(cancelOptions).toHaveLength(3)
  expect(cancelOptions.map((o) => o.rank)).toEqual([1, 2, 3])
  expect(cancelOptions[0].is_requested_action).toBe(true)
  expect(cancelOptions[0].is_retention_offer).toBe(false)
  expect(cancelOptions[0].charge).toEqual({ amount_minor: 1_840_000, currency: 'INR' })
  expect(cancelOptions[1].kind).toBe('waiver_then_cancel')
  expect(cancelOptions[2].kind).toBe('amend_dates')
  expect(cancelOptions[2].is_retention_offer).toBe(true)

  const reconfirmOptions = finalState.options.filter((o) => o.issue_id === 'iss_f1_3')
  expect(reconfirmOptions).toHaveLength(1)
  expect(reconfirmOptions[0].kind).toBe('reconfirm')

  // Hand-off brief created for TBOH-415907 / RF-77120
  expect(finalState.handoffs).toHaveLength(1)
  expect(finalState.handoffs[0].bookings).toContain('TBOH-415907')

  // Document discrepancy recorded (Q7M4T2 vs Q7M4TZ)
  expect(finalState.documents).toHaveLength(1)
  expect(finalState.documents[0].discrepancies?.[0]).toContain('Q7M4T2')
  expect(finalState.documents[0].discrepancies?.[0]).toContain('Q7M4TZ')

  const pendingConsents = finalState.consentRequests.filter((c) => c.state === 'pending')
  expect(pendingConsents).toHaveLength(1)
  expect(pendingConsents[0].quote_hash).toBe('sha256_9c4e7f12a8b3d051')

  expect(finalState.operations).toHaveLength(1)
  expect(finalState.operations[0].state).toBe('awaiting_consent')
  expect(operationStatusMeta(finalState.operations[0].state).completed).toBe(false)

  // Operation is NOT Completed in submitted or confirmed; only verified is Completed.
  const submittedState = boardReducer(finalState, {
    event: 'operation.updated',
    data: { ...F1_OPERATION, state: 'submitted' },
  })
  expect(operationStatusMeta(submittedState.operations[0].state)).toMatchObject({
    label: 'In progress (not yet verified)',
    completed: false,
  })

  const confirmedState = boardReducer(submittedState, {
    event: 'operation.updated',
    data: { ...F1_OPERATION, state: 'confirmed' },
  })
  expect(operationStatusMeta(confirmedState.operations[0].state)).toMatchObject({
    label: 'In progress (not yet verified)',
    completed: false,
  })

  const verifiedState = boardReducer(confirmedState, {
    event: 'operation.updated',
    data: { ...F1_OPERATION, state: 'verified' },
  })
  expect(operationStatusMeta(verifiedState.operations[0].state)).toMatchObject({
    label: 'Completed',
    completed: true,
  })
})

test('boardReducer ignores already-applied events on SSE reconnect replay', () => {
  const afterFirstPass = F1_STREAM_EVENTS.reduce((state, ev) => boardReducer(state, ev), initialBoardState())
  const afterReplay = F1_STREAM_EVENTS.reduce((state, ev) => boardReducer(state, ev), afterFirstPass)

  expect(afterReplay).toBe(afterFirstPass)
  expect(afterReplay.messages).toHaveLength(1)
  expect(afterReplay.issues).toHaveLength(3)
  expect(afterReplay.findings).toHaveLength(7)
})

test('extractClarificationCandidates splits multi-ref ambiguity strings into distinct button labels', () => {
  const state = initialBoardState({
    session: { ...F1_SESSION, status: 'waiting_user' },
    messages: [],
    issues: [
      {
        ...F1_ISSUES[0],
        status: 'awaiting_user',
        ambiguities: ['Multiple bookings match Rao: TBOH-418230, TBOH-419901'],
      },
    ],
    findings: [],
    options: [],
    consent_requests: [],
    operations: [],
    documents: [],
    handoffs: [],
  })

  expect(extractClarificationCandidates(state)).toEqual([
    { ref: 'TBOH-418230', label: 'TBOH-418230' },
    { ref: 'TBOH-419901', label: 'TBOH-419901' },
  ])
})

test('outcomeForIssue uses Completed and verified for non-cancellation verified operations', () => {
  const state = initialBoardState({
    session: F1_SESSION,
    messages: [],
    issues: [F1_ISSUES[0]],
    findings: [],
    options: [],
    consent_requests: [],
    operations: [{ ...F1_OPERATION, type: 'change_dates', state: 'verified' }],
    documents: [],
    handoffs: [],
  })

  expect(outcomeForIssue(state, F1_ISSUES[0])?.label).toBe('Completed and verified')
})

test('a replayed consent request never undoes a decision already recorded', () => {
  // On reload the stream replays from the start, but a decision made with the Approve button emits no event.
  const decided = { ...initialBoardState(), consentRequests: [{ ...F1_CONSENT_REQUEST, state: 'approved' as const }] }
  const replayed = boardReducer(decided, { event: 'consent.requested', data: F1_CONSENT_REQUEST })
  expect(replayed.consentRequests).toHaveLength(1)
  expect(replayed.consentRequests[0].state).toBe('approved')

  // A genuinely new request for the same consent is still applied while it is pending.
  const pending = boardReducer(initialBoardState(), { event: 'consent.requested', data: F1_CONSENT_REQUEST })
  const declined = boardReducer(pending, { event: 'consent.requested', data: { ...F1_CONSENT_REQUEST, state: 'declined' } })
  expect(declined.consentRequests[0].state).toBe('declined')
})
