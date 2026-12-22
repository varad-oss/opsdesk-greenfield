import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { Table, TableCell, TableHead, TableRow } from './Table'

test('a stacked table keeps each column name on its cell, for the card layout on small screens', () => {
  render(
    <Table aria-label="Tickets" stack>
      <thead>
        <tr>
          <TableHead>Ticket</TableHead>
          <TableHead>Status</TableHead>
        </tr>
      </thead>
      <tbody>
        <TableRow>
          <TableCell lead>Hotel overbooked</TableCell>
          <TableCell label="Status">Open</TableCell>
        </TableRow>
      </tbody>
    </Table>,
  )
  expect(screen.getByRole('columnheader', { name: 'Status' })).toBeInTheDocument()
  expect(screen.getByRole('cell', { name: 'Open' })).toHaveAttribute('data-label', 'Status')
  expect(screen.getByRole('cell', { name: 'Hotel overbooked' })).not.toHaveAttribute('data-label')
})
