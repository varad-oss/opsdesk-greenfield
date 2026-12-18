import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { MoneyText, SlaChip, SourceChip } from '.'

test('money uses Indian grouping and is exact to the paisa', () => {
  render(
    <>
      <MoneyText value={{ amount_minor: 5_520_000, currency: 'INR' }} />
      <MoneyText value={{ amount_minor: 1_234_567_89, currency: 'INR' }} />
    </>,
  )
  expect(screen.getByText('₹55,200.00')).toBeInTheDocument()
  expect(screen.getByText('₹12,34,567.89')).toBeInTheDocument()
})

test('the SLA chip says how long is left or overdue', () => {
  const { rerender } = render(<SlaChip state="at_risk" minutesRemaining={95} />)
  expect(screen.getByText('At risk, 1h 35m left')).toBeInTheDocument()
  rerender(<SlaChip state="breached" minutesRemaining={-20} />)
  expect(screen.getByText('Breached by 20m')).toBeInTheDocument()
})

test('a source link is only rendered for web addresses', () => {
  const source = { kind: 'web', ref: 'x', label: 'Page', as_of: '2026-12-18T00:00:00Z' } as const
  const { rerender } = render(<SourceChip source={{ ...source, url: 'javascript:alert(1)' }} />)
  expect(screen.queryByRole('link')).not.toBeInTheDocument()
  rerender(<SourceChip source={{ ...source, url: 'https://example.test/a' }} />)
  expect(screen.getByRole('link', { name: 'Page' })).toBeInTheDocument()
})
