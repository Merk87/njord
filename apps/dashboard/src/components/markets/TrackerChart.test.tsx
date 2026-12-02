import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it } from 'vitest'
import { ThemeProvider } from '../../theme'
import TrackerChart from './TrackerChart'

const points = [
  { date: '2026-11-27', value: 400000, note: '100 shares at $40.00' },
  { date: '2026-11-30', value: 412000, note: '100 shares at $41.20' },
]

describe('the markets tracker chart', () => {
  beforeEach(() => sessionStorage.clear())

  it('offers the same figures as a table', async () => {
    render(
      <ThemeProvider>
        <TrackerChart points={points} currency="USD" label="Value of ACME" />
      </ThemeProvider>,
    )
    expect(screen.getByRole('img', { name: 'Value of ACME' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'View as table' }))
    const table = screen.getByRole('table', { name: 'Value of ACME' })
    expect(within(table).getAllByRole('row')).toHaveLength(3)
    expect(table).toHaveTextContent('30 Nov 2026$4,120.00100 shares at $41.20')
  })
})
