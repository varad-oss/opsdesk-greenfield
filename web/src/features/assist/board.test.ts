import { expect, test } from 'vitest'
import { F1_OPERATION, F1_STREAM_EVENTS } from '@/api/fixtures/agent/f1'
import { boardReducer, initialBoardState, operationStatusMeta } from './board'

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
