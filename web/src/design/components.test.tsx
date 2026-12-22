import { fireEvent, render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { Button, Empty, EmptyState, EntityRef, labelFor, policyLabel, PriorityBadge, Stepper, TooltipProvider } from '.'
import { humanizeText } from './labels'

test('codes from the API become words, and unknown ones fall back to sentence case', () => {
  expect(labelFor('pending_supplier')).toBe('Waiting on supplier')
  expect(labelFor('handed_off')).toBe('Handed off to operations')
  expect(labelFor('refund_status')).toBe('Refund status')
  expect(labelFor('some_new_state')).toBe('Some new state')
  expect(policyLabel('refund.sla.days (kb_v1)')).toBe('Refund time limit')
  expect(policyLabel('waiver.force_majeure.airspace')).toBe('Force-majeure waiver (airspace closure)')
})

test('system sentences lose their raw codes', () => {
  expect(humanizeText('Refund RF-77120 is pending_supplier (9 days)')).toBe('Refund RF-77120 is waiting on supplier (9 days)')
  expect(humanizeText('Policy rule refund.sla.days (kb_v1) says 7')).toBe('Policy rule Refund time limit says 7')
  expect(humanizeText('Moves check-in to 2026-12-25 (3 nights)')).toBe('Moves check-in to 25 Dec 2026 (3 nights)')
})

test('a reference is shown with a copy button named after it', () => {
  render(<EntityRef>TBOH-418230</EntityRef>)
  expect(screen.getByText('TBOH-418230')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Copy TBOH-418230' })).toBeInTheDocument()
})

test('an empty value is a dash that still names what is missing', () => {
  render(<Empty label="No booking linked" />)
  expect(screen.getByText('No booking linked')).toHaveClass('sr-only')
  expect(screen.getByText('—')).toBeInTheDocument()
})

test('P1 is marked loudly and P3 stays plain', () => {
  render(
    <>
      <PriorityBadge priority="p1" />
      <PriorityBadge priority="p3" />
    </>,
  )
  expect(screen.getByLabelText('Priority 1')).toHaveTextContent('P1')
  expect(screen.getByLabelText('Priority 3')).toHaveTextContent('P3')
})

test('a disabled button can say why it is disabled', () => {
  render(
    <TooltipProvider>
      <Button disabled disabledReason="Type a reply first">
        Send reply
      </Button>
    </TooltipProvider>,
  )
  const button = screen.getByRole('button', { name: 'Send reply' })
  expect(button).toBeDisabled()
  fireEvent.focus(button.parentElement!)
  expect(button.parentElement).toHaveAttribute('tabindex', '0')
})

test('the stepper summarises progress and opens to the full list', () => {
  render(
    <Stepper
      steps={[
        { label: 'Understanding request', state: 'done' },
        { label: 'Checking bookings', state: 'done' },
        { label: 'Waiting for consent', state: 'waiting' },
        { label: 'Verifying outcome', state: 'upcoming' },
      ]}
    />,
  )
  const toggle = screen.getByRole('button', { name: /Step 3 of 4 · Waiting for consent/ })
  expect(toggle).toHaveAttribute('aria-expanded', 'false')
  fireEvent.click(toggle)
  expect(screen.getByText('Checking bookings')).toBeInTheDocument()
})

test('an empty state offers its next step', () => {
  render(
    <EmptyState title="No pending approvals" action={<button type="button">Open triage</button>}>
      Charges above the approval limit wait here.
    </EmptyState>,
  )
  expect(screen.getByText('No pending approvals')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Open triage' })).toBeInTheDocument()
})
