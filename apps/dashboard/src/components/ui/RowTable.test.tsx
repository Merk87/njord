import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ROW, RowTable } from './RowTable'

describe('RowTable', () => {
  it('lays the columns out once, on the list, and every row follows them', () => {
    render(
      <RowTable label="Accounts" columns="grid-cols-[2.25rem_minmax(0,1fr)_8rem]">
        <li className={ROW}>
          <span>A</span>
          <span>Alex Current</span>
          <span>£60.88</span>
        </li>
        <li className={ROW}>
          <span>S</span>
          <span>Sam Current</span>
          <span>£9,627.84</span>
        </li>
      </RowTable>,
    )
    const list = screen.getByRole('list', { name: 'Accounts' })
    expect(list).toHaveClass('grid', 'grid-cols-[2.25rem_minmax(0,1fr)_8rem]')
    expect(list.parentElement).toHaveClass('@container') // columns answer to the box, not the screen
    for (const row of within(list).getAllByRole('listitem')) expect(row).toHaveClass('col-span-full', 'grid-cols-subgrid')
  })
})
